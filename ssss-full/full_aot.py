"""Read-only, private real x86 AOT generation and native compile; no game launch."""
import collections
import hashlib
import json
import os
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import time
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32
from capstone.x86 import X86_OP_IMM

ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-full"
ROOT.mkdir(parents=True,exist_ok=True)
OUT=pathlib.Path("build-ssss-full")
OUT.mkdir(exist_ok=True)
SOURCE=ROOT/"source.exe"
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"ssss-port"))
import inspect_pe as prior

def report(name,data):
    (OUT/name).write_text(json.dumps(data,indent=2),encoding="utf-8")

def fetch():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    info=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    cred=service_account.Credentials.from_service_account_info(info,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    prior.get(api,prior.EXE,SOURCE)
    print("PRIVATE_SOURCE_VERIFIED",flush=True)

def checked_pe():
    if SOURCE.stat().st_size!=prior.EXE[1] or hashlib.sha256(SOURCE.read_bytes()).hexdigest()!=prior.EXE[2]:
        raise RuntimeError("Private source identity mismatch")
    pe=pefile.PE(str(SOURCE),fast_load=True)
    if pe.FILE_HEADER.Machine!=0x14c or pe.OPTIONAL_HEADER.Magic!=0x10b:
        raise RuntimeError("Not PE32 x86")
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY[x] for x in
        ("IMAGE_DIRECTORY_ENTRY_IMPORT","IMAGE_DIRECTORY_ENTRY_BASERELOC","IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")])
    return pe

def make_catalog(pe):
    base=pe.OPTIONAL_HEADER.ImageBase
    sec=[s for s in pe.sections if s.Characteristics&0x20000000]
    code=[(base+s.VirtualAddress,bytes(s.get_data()[:min(s.SizeOfRawData,s.Misc_VirtualSize or s.SizeOfRawData)])) for s in sec]
    def in_code(a):
        return any(v<=a<v+len(b) for v,b in code)
    entry=base+pe.OPTIONAL_HEADER.AddressOfEntryPoint
    direct=collections.Counter()
    branch=collections.Counter()
    prologues=set()
    pointer=collections.Counter()
    hist=collections.Counter()
    md=Cs(CS_ARCH_X86,CS_MODE_32)
    md.skipdata=True
    print("[1/3] Scan complete executable sections for direct call targets",flush=True)
    for va,data in code:
        # Linear decode is a seed source, not proof of reachability.
        count=0
        start=time.monotonic()
        for a,n,m,ops in md.disasm_lite(data,va):
            hist[m]+=1
            if m=="call" and ops.startswith("0x"):
                try: dst=int(ops,16)
                except ValueError: continue
                if in_code(dst):
                    direct[dst]+=1
            if m=="jmp" and ops.startswith("0x"):
                try: dst=int(ops,16)
                except ValueError: dst=-1
                if in_code(dst):
                    branch[dst]+=1
            off=a-va
            if off>=1 and (a%16==0 or data[off-1]==0xcc):
                if data[off:off+3] in (b"\x55\x8b\xec",b"\x55\x89\xe5"):
                    prologues.add(a)
            count+=1
            if count%250000==0:
                print(f"Scan {100*(a-va)/max(len(data),1):.1f}% | {count:,} decoded | {count/max(time.monotonic()-start,.01):,.0f} insn/s",flush=True)
    print("[2/3] Recover relocation-backed code pointer candidates",flush=True)
    for block in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]):
        for e in block.entries:
            if e.type==3:
                b=pe.get_data(e.rva,4)
                if len(b)==4:
                    dst=struct.unpack("<I",b)[0]
                    if in_code(dst):
                        pointer[dst]+=1
    print("[3/3] Record exact import ABI inventory",flush=True)
    imports={}
    for d in getattr(pe,"DIRECTORY_ENTRY_IMPORT",[]):
        imports[d.dll.decode("ascii","replace").lower()]=[
            x.name.decode("ascii","replace") if x.name else "#"+str(x.ordinal) for x in d.imports]
    report("catalog.json",{"source_sha256":prior.EXE[2],"code_bytes":sum(len(b) for _,b in code),
        "direct_call_target_candidates":len(direct),"relocation_pointer_candidates":len(pointer),
        "direct_jump_candidates":len(branch),"aligned_prologue_candidates":len(prologues),
        "candidate_union":len(set(direct)|set(pointer)|set(branch)|prologues|{entry}),
        "opcode_counts":dict(hist.most_common(100)),"imports":imports,
        "limitation":"linear direct-call and relocation seeds; not full CFG, not execution coverage"})
    # Entry first, followed by commonly referenced direct targets, then candidates sampled
    # across the entire code image rather than just a single start-up region.
    ordered=[entry]+[a for a,_ in direct.most_common(384)]
    candidates=sorted(set(direct)|set(pointer)|set(branch)|prologues)
    stride=max(1,len(candidates)//1800)
    ordered+=candidates[::stride]
    ordered+=candidates
    return list(dict.fromkeys(ordered)),code

def patch_cpu_header(vendor,dest):
    text=vendor.read_text()
    # Pin and verify the exact shape of the six non-aligned scalar accessors.
    start=text.index("static inline uint8_t  rd8")
    end=text.index("/* ---- fs:-relative",start)
    body=[]
    for typ,n in [("uint8_t",8),("uint16_t",16),("uint32_t",32)]:
        body.append(f"static inline {typ} rd{n}(uint32_t a) {{ {typ} v; memcpy(&v,ssss_guest_ptr(a,sizeof v),sizeof v); return v; }}")
        body.append(f"static inline void wr{n}(uint32_t a,{typ} v) {{ memcpy(ssss_guest_ptr(a,sizeof v),&v,sizeof v); }}")
    text=text[:start]+"\n".join(body)+"\n\n"+text[end:]
    # Remaining casts in pinned upstream are memcpy or 32-bit atomics.
    lines=[]
    for line in text.splitlines():
        if "(uintptr_t)a" in line:
            if "memcpy" in line:
                n=re.search(r",\s*(\d+)\s*\)",line)
                if not n: raise RuntimeError("Unrecognized memcpy pointer: "+line)
                width=int(n.group(1))
                line=line.replace("(uintptr_t)a",f"ssss_guest_ptr(a,{width}u)")
            elif "_Interlocked" in line or "__sync_" in line:
                line=line.replace("(uintptr_t)a","ssss_guest_atomic32(a)")
            else:
                raise RuntimeError("Unhandled guest address helper")
        lines.append(line)
    text="\n".join(lines)+"\n"
    assert "(uintptr_t)a" not in text
    text=text.replace("#include <stdint.h>","#include <stdint.h>\n#include <stdlib.h>\n#include <stddef.h>\nvoid *ssss_guest_ptr(uint32_t,size_t);\nvoid *ssss_guest_atomic32(uint32_t);",1)
    dest.write_text(text)

def compile_real():
    pe=checked_pe()
    entries,code=make_catalog(pe)
    vendor=pathlib.Path(os.environ["RUNNER_TEMP"])/"pcrecomp"
    sys.path.insert(0,str(vendor))
    from tools.pe.pe_analyze import analyze_pe,build_iat_map
    from tools.disasm.disasm32 import Disassembler
    from tools.lift import lift32_cpu
    info=analyze_pe(str(SOURCE))
    iat=build_iat_map(info)
    raw=SOURCE.read_bytes()
    dis=Disassembler(raw,info.image_base,info.sections)
    lift32_cpu.IMAGE_BASE=info.image_base
    lf=lift32_cpu.Lifter(str(SOURCE),pe.OPTIONAL_HEADER.SizeOfImage,
                         lambda a,n:pe.get_data(a-info.image_base,n))
    lf.reloc_vas={info.image_base+e.rva for b in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]) for e in b.entries if e.type==3}
    native=pathlib.Path(__file__).resolve().parents[1]/"ssss-native"
    hdr=ROOT/"cpu.h"
    patch_cpu_header(vendor/"runtime/recomp32_cpu/cpu.h",hdr)
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    flags=["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,
           "-std=gnu11","-O1","-Werror=implicit-function-declaration","-I",str(ROOT)]
    print("[4/6] Build native guest memory adapter and run tests on Apple ARM64",flush=True)
    test=ROOT/"mem-test"
    subprocess.run(["clang","-std=gnu11","-O2","-I",str(ROOT),str(native/"guest_memory.c"),str(native/"memory_test.c"),"-o",str(test)],check=True)
    subprocess.run([str(test)],check=True)
    subprocess.run(flags+["-c",str(native/"guest_memory.c"),"-o",str(ROOT/"guest-memory-ios.o")],check=True)
    print("[5/6] Lift actual recovered function bodies; reject ambiguous or unsupported extents",flush=True)
    counts=collections.Counter()
    generated=[]
    failures=collections.Counter()
    print(f"Initial complete candidate catalog: {len(entries):,} distinct entries",flush=True)
    unsupported=collections.Counter()
    compile_errors=collections.Counter()
    compiled=[]
    objects=[]
    seen=set(entries)
    def add_targets(targets):
        for a in targets:
            if isinstance(a,int) and a not in seen and any(v<=a<v+len(b) for v,b in code):
                seen.add(a)
                entries.append(a)
    start=time.monotonic()
    for idx,a in enumerate(entries,1):
        counts["attempted"]+=1
        try:
            f=dis.disassemble_function(a,iat)
            if not f or not f.blocks: raise ValueError("no CFG")
            add_targets(sorted(set(f.calls_to)|set(f.jump_targets)))
            inst={i.address:i for b in f.blocks.values() for i in b.instructions}
            if not inst or len(inst)>1024 or f.end-a>8192 or f.end<=a:
                raise ValueError("large or empty extent")
            # CPU lifter uses a linear extent: admit only CFGs with no holes.
            cur=a
            for addr,i in sorted(inst.items()):
                if addr!=cur: raise ValueError("noncontiguous CFG")
                cur=addr+i.size
            if cur!=f.end: raise ValueError("extent mismatch")
            body=lf.lift_function(pe.get_data(a-info.image_base,cur-a),a)
            if "RECOMP_TODO(" in body:
                for m in re.finditer(r'RECOMP_TODO\([^,]+,\s*"([A-Za-z0-9_]+)',body):
                    unsupported[m.group(1).lower()]+=1
                raise ValueError("unsupported instruction")
            if "extent ends mid-function" in body:
                raise ValueError("open extent")
            generated.append((a,body,len(inst),cur-a))
            counts["lifted"]+=1
        except Exception as e:
            failures[str(e)[:100] if isinstance(e,ValueError) else type(e).__name__]+=1
        if idx%500==0 or idx==len(entries):
            elapsed=max(time.monotonic()-start,.01)
            total=len(entries)
            print(f"Lift {idx:,}/{total:,} | {100*idx/total:.1f}% | accepted {counts['lifted']:,} | ETA current queue {(total-idx)*elapsed/idx:.0f}s",flush=True)
    limit=len(entries)
    if not generated: raise RuntimeError("No actual functions lifted")
    print("[6/6] Compile private translated code to iOS ARM64 object batches",flush=True)
    head='#include "cpu.h"\nvoid dispatch(CPU *,uint32_t);\n'
    # Source and objects remain inside runner temp, never uploaded to public artifacts.
    def compile_batch(batch,tag):
        source=ROOT/f"lift-{tag}.c"
        obj=ROOT/f"lift-{tag}.o"
        source.write_text(head+"\n".join(x[1] for x in batch))
        r=subprocess.run(flags+["-c",str(source),"-o",str(obj)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=180)
        if r.returncode==0:
            desc=subprocess.check_output(["file",str(obj)],text=True)
            if "Mach-O" not in desc or "arm64" not in desc:
                raise RuntimeError("Invalid native object architecture")
            counts["compiled"]+=len(batch)
            counts["compiled_instruction_occurrences"]+=sum(x[2] for x in batch)
            counts["compiled_guest_bytes_with_overlap"]+=sum(x[3] for x in batch)
            objects.append(obj)
            compiled.extend((x[0],x[2],x[3]) for x in batch)
        elif len(batch)>1:
            mid=len(batch)//2
            compile_batch(batch[:mid],tag+"a")
            compile_batch(batch[mid:],tag+"b")
        else:
            counts["compile_failed"]+=1
            diagnostics=r.stderr.lower()
            category="other compiler error"
            for needle,label in [("undeclared label","missing branch label"),("undefined label","missing branch label"),("duplicate label","duplicate branch label"),("undeclared function","missing function declaration"),("undeclared identifier","missing identifier"),("redefinition","symbol redefinition"),("incompatible","incompatible types"),("expected","invalid generated syntax"),("non-void","return type")]:
                if needle in diagnostics:
                    category=label
                    break
            compile_errors[category]+=1
        source.unlink(missing_ok=True)
    compile_start=time.monotonic()
    for off in range(0,len(generated),96):
        compile_batch(generated[off:off+96],str(off))
        done=min(off+96,len(generated))
        elapsed=max(time.monotonic()-compile_start,.01)
        print(f"Compile {done:,}/{len(generated):,} | {100*done/len(generated):.1f}% | native functions {counts['compiled']:,} | ETA {(len(generated)-done)*elapsed/done:.0f}s",flush=True)
        report("aot.json",{"metrics":dict(counts),"rejected":dict(failures),"source":prior.EXE[2],
            "target":"arm64-apple-ios26.0","status":"private object compilation, not linked or executed",
            "x87_precision":"vendor models x87 as double; extended precision still needs validation",
            "unsupported_mnemonics":dict(unsupported),"compiler_error_categories":dict(compile_errors),
            "candidate_count":limit,"limitation":"candidate catalog, not full proven CFG; no public binary publication; no authentication changes"})
    if counts["compiled"]==0: raise RuntimeError("No real functions compiled")
    print("REAL_AOT_IOS_OBJECTS_OK",json.dumps(dict(counts)),flush=True)
    print("[7/8] Generate static dispatch registry and calculate union byte coverage",flush=True)
    intervals=sorted((a,a+n) for a,_,n in compiled)
    merged=[]
    for a,b in intervals:
        if merged and a<=merged[-1][1]:
            merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:
            merged.append((a,b))
    union_bytes=sum(b-a for a,b in merged)
    code_bytes=sum(len(b) for _,b in code)
    addresses=sorted(a for a,_,_ in compiled)
    entry=pe.OPTIONAL_HEADER.ImageBase+pe.OPTIONAL_HEADER.AddressOfEntryPoint
    pe.close()
    dispatch_src=ROOT/"static_dispatch.c"
    with dispatch_src.open("w") as f:
        f.write('#include "cpu.h"\n#include <stdio.h>\n')
        for a in addresses:
            f.write(f"extern void L_{a:08X}(CPU *);\n")
        f.write("typedef struct {uint32_t addr; void (*fn)(CPU *);} Entry;\nstatic const Entry registry[]={\n")
        for a in addresses:
            f.write(f"{{0x{a:08X}u,L_{a:08X}}},\n")
        f.write("};\nsize_t ssss_registry_count(void){return sizeof registry/sizeof registry[0];}\n")
        f.write('void dispatch(CPU *c,uint32_t a){size_t lo=0,hi=ssss_registry_count();\n'
                'if(g_image_delta!=0){fputs("Relocated image dispatch not validated\\n",stderr);abort();}\n'
                'while(lo<hi){size_t m=lo+(hi-lo)/2;if(registry[m].addr<a)lo=m+1;else hi=m;}\n'
                'if(lo<ssss_registry_count() && registry[lo].addr==a){registry[lo].fn(c);return;}\n'
                'fprintf(stderr,"Unresolved guest target %08x\\n",a);abort();}\n')
    dispatch_obj=ROOT/"static-dispatch.o"
    subprocess.run(flags+["-c",str(dispatch_src),"-o",str(dispatch_obj)],check=True)
    objects.extend([dispatch_obj,ROOT/"guest-memory-ios.o"])
    archive=ROOT/"libssss_aot.a"
    # Darwin libtool accepts a file list, avoiding argument limits for large catalogs.
    filelist=ROOT/"objects.list"
    filelist.write_text("\n".join(str(p) for p in objects)+"\n")
    subprocess.run(["xcrun","libtool","-static","-o",str(archive),"-filelist",str(filelist)],check=True)
    # A link-only check, never run the game or export a dummy executable as IPA.
    main=ROOT/"linkcheck.c"
    main.write_text("#include <stddef.h>\nextern size_t ssss_registry_count(void);\nint main(void){return ssss_registry_count()==0;}\n")
    link=subprocess.run(flags+[str(main),"-Wl,-force_load,"+str(archive),"-o",str(ROOT/"linkcheck")],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,timeout=300)
    link_ok=link.returncode==0
    counts["linked_native_archive"]=int(link_ok)
    metrics={"metrics":dict(counts),"candidate_count":limit,"source_sha256":prior.EXE[2],
        "compiled_unique_code_bytes":union_bytes,"executable_section_bytes":code_bytes,
        "compiled_byte_ratio_pct":round(100*union_bytes/max(code_bytes,1),4),
        "entrypoint_compiled":entry in addresses,"unsupported_mnemonics":dict(unsupported),
        "rejected":dict(failures),"compiler_error_categories":dict(compile_errors),
        "link_check_passed":link_ok,"complete_game":False,
        "limitations":["candidate discovery is not complete proven CFG coverage","executable sections contain padding and data",
                       "unresolved dispatch traps rather than bypassing calls","no Win32 import implementations linked",
                       "no game execution; x87 extended precision and ABI still require validation"]}
    report("aot.json",metrics)
    print("FULL_CATALOG_AOT_REPORT",json.dumps(metrics),flush=True)
    print("[8/8] Archive private reusable ARM64 objects and aggregate report",flush=True)
    import zipfile
    dest=ROOT/"SSSS-native-objects.zip"
    with zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
        z.write(archive,"libssss_aot.a")
        z.write(OUT/"aot.json","aot.json")
        z.write(OUT/"catalog.json","catalog.json")
        z.write(hdr,"cpu.h")
    print("PRIVATE_NATIVE_ARCHIVE_READY",dest.stat().st_size,flush=True)

def upload():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    path=ROOT/"SSSS-native-objects.zip"
    if not path.is_file() or path.stat().st_size<1024:
        raise RuntimeError("No compiled archive")
    secret=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    credentials=service_account.Credentials.from_service_account_info(secret,scopes=["https://www.googleapis.com/auth/drive"])
    api=build("drive","v3",credentials=credentials,cache_discovery=False)
    id="1urYIZwDrJxRIUeCfoBKBNIgxs5hvnomB"
    m=api.files().get(fileId=id,fields="id,name,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
    if m.get("trashed") or prior.ROOT_ID not in m.get("parents",[]) or m.get("name") not in {"SSSS-native-objects.pending","SSSS-native-objects.zip"}:
        raise RuntimeError("Unexpected private destination")
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(8*1024*1024),b""):h.update(b)
    req=api.files().update(fileId=id,body={"name":"SSSS-native-objects.zip","mimeType":"application/zip"},
        media_body=MediaFileUpload(str(path),mimetype="application/zip",chunksize=8*1024*1024,resumable=True),
        fields="id,name,size,sha256Checksum,parents",supportsAllDrives=True)
    start=time.monotonic()
    response=None
    while response is None:
        status,response=req.next_chunk(num_retries=5)
        if status:
            n=status.resumable_progress; total=path.stat().st_size
            speed=n/max(time.monotonic()-start,.01)
            print(f"Private upload {100*n/total:.1f}% | {speed/1024**2:.1f} MiB/s | ETA {(total-n)/max(speed,1):.0f}s",flush=True)
    if int(response["size"])!=path.stat().st_size or response.get("sha256Checksum")!=h.hexdigest():
        raise RuntimeError("Drive readback checksum mismatch")
    print("DRIVE_NATIVE_OBJECTS_OK",h.hexdigest(),flush=True)

if __name__=="__main__":
    action=sys.argv[1]
    if action=="fetch": fetch()
    elif action=="catalog":
        pe=checked_pe(); make_catalog(pe); pe.close()
    elif action=="compile": compile_real()
    elif action=="upload": upload()
    else: raise SystemExit("Unknown action")
