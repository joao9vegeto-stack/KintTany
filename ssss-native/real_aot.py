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

ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-native"
ROOT.mkdir(parents=True,exist_ok=True)
OUT=pathlib.Path("build-ssss-native")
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
        "candidate_union":len(set(direct)|set(pointer)|{entry}),
        "opcode_counts":dict(hist.most_common(100)),"imports":imports,
        "limitation":"linear direct-call and relocation seeds; not full CFG, not execution coverage"})
    # Entry first, followed by commonly referenced direct targets, then candidates sampled
    # across the entire code image rather than just a single start-up region.
    ordered=[entry]+[a for a,_ in direct.most_common(384)]
    candidates=sorted(set(direct)|set(pointer))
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
    native=pathlib.Path(__file__).resolve().parent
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
    limit=2400
    start=time.monotonic()
    for idx,a in enumerate(entries[:limit],1):
        counts["attempted"]+=1
        try:
            f=dis.disassemble_function(a,iat)
            if not f or not f.blocks: raise ValueError("no CFG")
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
            if "RECOMP_TODO(" in body or "extent ends mid-function" in body:
                raise ValueError("unsupported or open extent")
            generated.append((a,body,len(inst),cur-a))
            counts["lifted"]+=1
        except Exception as e:
            failures[str(e)[:100] if isinstance(e,ValueError) else type(e).__name__]+=1
        if idx%100==0 or idx==limit:
            elapsed=max(time.monotonic()-start,.01)
            print(f"Lift {idx}/{limit} | {100*idx/limit:.1f}% | accepted {counts['lifted']} | ETA {(limit-idx)*elapsed/idx:.0f}s",flush=True)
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
        elif len(batch)>1:
            mid=len(batch)//2
            compile_batch(batch[:mid],tag+"a")
            compile_batch(batch[mid:],tag+"b")
        else:
            counts["compile_failed"]+=1
        source.unlink(missing_ok=True)
        obj.unlink(missing_ok=True)
    for off in range(0,len(generated),48):
        compile_batch(generated[off:off+48],str(off))
        print(f"Compile {min(off+48,len(generated))}/{len(generated)} | native functions {counts['compiled']}",flush=True)
        report("aot.json",{"metrics":dict(counts),"rejected":dict(failures),"source":prior.EXE[2],
            "target":"arm64-apple-ios26.0","status":"private object compilation, not linked or executed",
            "x87_precision":"vendor models x87 as double; extended precision still needs validation",
            "limitation":"bounded selection; no executable code or objects published; no authentication changes"})
    pe.close()
    if counts["compiled"]==0: raise RuntimeError("No real functions compiled")
    print("REAL_AOT_IOS_OBJECTS_OK",json.dumps(dict(counts)),flush=True)

if __name__=="__main__":
    action=sys.argv[1]
    if action=="fetch": fetch()
    elif action=="catalog":
        pe=checked_pe(); make_catalog(pe); pe.close()
    elif action=="compile": compile_real()
    else: raise SystemExit("Unknown action")
