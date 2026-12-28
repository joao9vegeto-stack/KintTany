"""Incremental private AOT CFG recovery. No game execution; no authentication changes."""
import collections
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time
import zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"ssss-full"))
import full_aot as full
full.ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-cfg"
full.ROOT.mkdir(exist_ok=True)
full.OUT=pathlib.Path("build-ssss-cfg")
full.OUT.mkdir(exist_ok=True)
full.SOURCE=full.ROOT/"source.exe"
R=full.ROOT
O=full.OUT
BASE=("1urYIZwDrJxRIUeCfoBKBNIgxs5hvnomB",169580633,"5d0081b6436ddaeb330157b3d0afae72dec14ee362299987b6c9adc3b396215f")
DEST="136q81FsiwtGDxWkRGEZfw4EMMQpNO13j"
ARCHIVE=R/"SSSS-native-cfg.zip"

def drive(write=False):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    data=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    cred=service_account.Credentials.from_service_account_info(data,scopes=["https://www.googleapis.com/auth/drive"+("" if write else ".readonly")])
    return build("drive","v3",credentials=cred,cache_discovery=False)

def fetch():
    api=drive()
    full.prior.get(api,full.prior.EXE,full.SOURCE)
    full.prior.get(api,BASE,R/"base.zip")
    print("SOURCE_AND_NATIVE_BASE_VERIFIED",flush=True)

def compile_all():
    pe=full.checked_pe()
    entries,code=full.make_catalog(pe)
    vendor=pathlib.Path(os.environ["RUNNER_TEMP"])/"pcrecomp"
    sys.path.insert(0,str(vendor))
    from tools.pe.pe_analyze import analyze_pe,build_iat_map
    from tools.disasm.disasm32 import Disassembler
    from tools.lift import lift32_cpu
    info=analyze_pe(str(full.SOURCE))
    iat=build_iat_map(info)
    dis=Disassembler(full.SOURCE.read_bytes(),info.image_base,info.sections)
    lift32_cpu.IMAGE_BASE=info.image_base
    lf=lift32_cpu.Lifter(str(full.SOURCE),pe.OPTIONAL_HEADER.SizeOfImage,lambda a,n:pe.get_data(a-info.image_base,n))
    lf.reloc_vas={info.image_base+e.rva for b in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]) for e in b.entries if e.type==3}
    entry=info.image_base+pe.OPTIONAL_HEADER.AddressOfEntryPoint
    hdr=R/"cpu.h"
    full.patch_cpu_header(vendor/"runtime/recomp32_cpu/cpu.h",hdr)
    base=R/"base.a"
    with zipfile.ZipFile(R/"base.zip") as z:
        meta=json.loads(z.read("aot.json"))
        if meta["source_sha256"]!=full.prior.EXE[2] or not meta["link_check_passed"]:
            raise RuntimeError("Wrong prior library")
        with z.open("libssss_aot.a") as f,base.open("wb") as out:
            shutil.copyfileobj(f,out,8*1024**2)
    symbols=subprocess.check_output(["xcrun","nm","-gU",str(base)],text=True)
    old={int(m,16) for m in re.findall(r'\b_L_([0-9A-Fa-f]{8})\s*$',symbols,re.M)}
    if len(old)!=meta["metrics"]["compiled"]:
        raise RuntimeError("Base symbol count mismatch")
    members=subprocess.check_output(["xcrun","ar","-t",str(base)],text=True).splitlines()
    if members.count("static-dispatch.o")!=1:
        raise RuntimeError("Cannot safely replace dispatch registry")
    subprocess.run(["xcrun","ar","-d",str(base),"static-dispatch.o"],check=True)
    print(f"[1/4] Reuse {len(old):,} previous native entries; recover missing entries",flush=True)
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    flags=["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=gnu11","-O1","-Werror=implicit-function-declaration","-I",str(R)]
    counts=collections.Counter()
    rejected=collections.Counter()
    mnemonics=collections.Counter()
    compiler_errors=collections.Counter()
    new={}
    objs=[]
    pending=[]
    # Seed missing only; prioritize the process entry point.
    queue=list(dict.fromkeys([entry]+[a for a in entries if a not in old]))
    seen=set(queue)|old
    def in_code(a):
        return any(v<=a<v+len(b) for v,b in code)
    def add(a):
        if isinstance(a,int) and a not in seen and in_code(a):
            seen.add(a)
            queue.append(a)
    def emit(a,f):
        # Recover the actual graph; do not decode bytes in gaps as instructions.
        blocks={}
        for start,b in f.blocks.items():
            if not b.instructions or b.end<=start:
                continue
            raw=pe.get_data(start-info.image_base,b.end-start)
            ins=list(lf.md.disasm(raw,start))
            expected=[(i.address,i.size) for i in b.instructions]
            if [(i.address,i.size) for i in ins]!=expected:
                raise ValueError("block decode disagreement")
            blocks[start]=ins
        if a not in blocks:
            raise ValueError("missing start block")
        all_intervals=sorted((i.address,i.address+i.size) for ins in blocks.values() for i in ins)
        if any(b>c for (_,b),(c,_) in zip(all_intervals,all_intervals[1:])):
            raise ValueError("overlapping CFG instructions")
        labels=set(blocks)
        lf.func_start=a
        lf.func_end=max(b[-1].address+b[-1].size for b in blocks.values())
        lf.jumptables={}
        lines=[f"void L_{a:08X}(CPU *c){{",f"goto L_{a:08X};"]
        for start,ins in sorted(blocks.items()):
            lines.append(f"L_{start:08X}: ;")
            for i in ins:
                if i.mnemonic=="int3":
                    raise ValueError("breakpoint or padding in CFG")
                statements=lf.translate(i,labels)
                for statement in statements:
                    if "RECOMP_TODO(" in statement:
                        mnemonics[i.mnemonic]+=1
                        raise ValueError("unsupported instruction")
                    lines.append(statement)
            last=ins[-1]
            if last.mnemonic.split()[-1] not in {"ret","retn","retf","jmp","iret","iretd","hlt"}:
                nxt=last.address+last.size
                if nxt in labels:
                    lines.append(f"goto L_{nxt:08X};")
                elif in_code(nxt):
                    add(nxt)
                    lines.append(f"dispatch(c,0x{nxt:08X}u);return;")
                else:
                    raise ValueError("fallthrough outside executable section")
        lines.append("}")
        body="\n".join(lines)
        for t in re.findall(r'dispatch\(c,\s*0x([0-9a-fA-F]+)u?\)',body):
            add(int(t,16))
        return body,all_intervals
    def compile_batch(batch,tag):
        src=R/f"cfg-{tag}.c"
        obj=R/f"cfg-{tag}.o"
        src.write_text('#include "cpu.h"\nvoid dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'+"\n".join(x[1] for x in batch))
        try:
            run=subprocess.run(flags+["-c",str(src),"-o",str(obj)],capture_output=True,text=True,timeout=300)
            success=run.returncode==0
            err=run.stderr
        except subprocess.TimeoutExpired:
            success=False;err="compiler timeout"
        src.unlink(missing_ok=True)
        if success:
            objs.append(obj)
            for a,_,iv in batch:
                new[a]=iv
            counts["compiled"]+=len(batch)
        elif len(batch)>1:
            mid=len(batch)//2
            compile_batch(batch[:mid],tag+"a")
            compile_batch(batch[mid:],tag+"b")
        else:
            counts["compiler_rejected"]+=1
            # Keep only compiler error categories; generated source is private.
            msg=re.search(r"error: (.*)",err)
            cat=msg.group(1) if msg else "compiler timeout or no diagnostic"
            cat=re.sub(r"0x[0-9a-fA-F]+|\bL_[0-9a-fA-F]+\b","<address>",cat)
            compiler_errors[cat[:160]]+=1
            if batch[0][0]==entry:
                print("ENTRYPOINT_COMPILER_REJECTED",cat[:160],flush=True)
    start=time.monotonic()
    for n,a in enumerate(queue,1):
        counts["attempted"]+=1
        try:
            f=dis.disassemble_function(a,iat)
            if not f or not f.blocks:
                raise ValueError("no CFG")
            for t in sorted(set(f.calls_to)|set(f.jump_targets)):
                add(t)
            body,iv=emit(a,f)
            pending.append((a,body,iv))
            counts["lifted"]+=1
            if a==entry:
                compile_batch(pending,"entry")
                pending=[]
                print("ENTRYPOINT_NATIVE_OBJECT",a in new,flush=True)
        except Exception as e:
            why=str(e) if isinstance(e,ValueError) else type(e).__name__
            rejected[why[:120]]+=1
            if a==entry:
                print("ENTRYPOINT_LIFT_REJECTED",why[:120],flush=True)
        if len(pending)>=96:
            compile_batch(pending,str(n))
            pending=[]
        if n%500==0 or n==len(queue):
            elapsed=max(time.monotonic()-start,.01)
            print(f"CFG {n:,}/{len(queue):,} | {100*n/len(queue):.1f}% | new compiled {counts['compiled']:,} | ETA current queue {(len(queue)-n)*elapsed/n:.0f}s",flush=True)
            full.report("cfg-progress.json",{"counts":dict(counts),"rejected":dict(rejected),"entrypoint_compiled":entry in new,"compiler_errors":dict(compiler_errors),"unsupported_mnemonics":dict(mnemonics)})
    if pending:
        compile_batch(pending,"tail")
    print("[2/4] Rebuild native dispatch registry",flush=True)
    addresses=sorted(old|new.keys())
    reg=R/"cfg-dispatch.c"
    with reg.open("w") as f:
        f.write('#include "cpu.h"\n#include <stdio.h>\n')
        for a in addresses:
            f.write(f"extern void L_{a:08X}(CPU *);\n")
        f.write("typedef struct{uint32_t a;void(*fn)(CPU*);} Entry;\nstatic const Entry registry[]={\n")
        for a in addresses:
            f.write(f"{{0x{a:08X}u,L_{a:08X}}},\n")
        f.write("};\nsize_t ssss_registry_count(void){return sizeof registry/sizeof registry[0];}\n")
        f.write('void dispatch(CPU*c,uint32_t a){size_t l=0,h=ssss_registry_count();'
                'if(g_image_delta){fputs("Relocated dispatch not validated\\n",stderr);abort();}'
                'while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}'
                'if(l<ssss_registry_count()&&registry[l].a==a){registry[l].fn(c);return;}'
                'fprintf(stderr,"Unresolved guest target %08x\\n",a);abort();}\n'
                'void dispatch_jmp(CPU*c,uint32_t a){dispatch(c,a);}\n')
    reg_obj=R/"cfg-dispatch.o"
    subprocess.run(flags+["-c",str(reg),"-o",str(reg_obj)],check=True)
    outlib=R/"libssss_aot.a"
    filelist=R/"objects.list"
    filelist.write_text("\n".join(str(p) for p in [base,reg_obj,*objs])+"\n")
    subprocess.run(["xcrun","libtool","-static","-o",str(outlib),"-filelist",str(filelist)],check=True)
    print("[3/4] Verify full native static link without executing game",flush=True)
    main=R/"main.c"
    main.write_text("#include <stddef.h>\nextern size_t ssss_registry_count(void);\nint main(void){return ssss_registry_count()==0;}\n")
    result=subprocess.run(flags+[str(main),"-Wl,-force_load,"+str(outlib),"-o",str(R/"linkcheck")],capture_output=True,text=True,timeout=300)
    link_ok=result.returncode==0
    iv=sorted(i for v in new.values() for i in v)
    merged=[]
    for a,b in iv:
        if merged and a<=merged[-1][1]:
            merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    metrics={"base_compiled_entries":len(old),"new_compiled_entries":len(new),
        "total_compiled_entries":len(addresses),"new_unique_code_bytes_before_base_overlap":sum(b-a for a,b in merged),
        "entrypoint_compiled":entry in old or entry in new,"link_check_passed":link_ok,
        "source_sha256":full.prior.EXE[2],"counts":dict(counts),"rejected":dict(rejected),
        "compiler_errors":dict(compiler_errors),"unsupported_mnemonics":dict(mnemonics),
        "complete_game":False,"limitations":["No proven runtime coverage or Win32 integration",
        "Existing entries may overlap or be false positives","Indirect and external calls trap if unresolved",
        "Cross-function tail dispatch stack depth not validated","No game execution"]}
    full.report("cfg-result.json",metrics)
    print("CFG_RECOVERY_RESULT",json.dumps(metrics),flush=True)
    if not link_ok:
        raise RuntimeError("Native link check failed; previous library preserved")
    if not new:
        raise RuntimeError("No incremental native recovery")
    print("[4/4] Preserve linked incremental archive",flush=True)
    with zipfile.ZipFile(ARCHIVE,"w",compression=zipfile.ZIP_STORED,allowZip64=True) as z:
        z.write(outlib,"libssss_aot.a")
        z.write(O/"cfg-result.json","cfg-result.json")
        z.write(hdr,"cpu.h")
    pe.close()

def upload():
    from googleapiclient.http import MediaFileUpload
    api=drive(True)
    m=api.files().get(fileId=DEST,fields="id,name,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
    if m.get("trashed") or full.prior.ROOT_ID not in m.get("parents",[]) or m.get("name") not in {"SSSS-native-cfg.pending","SSSS-native-cfg.zip"}:
        raise RuntimeError("Unexpected destination")
    h=hashlib.sha256()
    with ARCHIVE.open("rb") as f:
        for b in iter(lambda:f.read(8*1024**2),b""):h.update(b)
    req=api.files().update(fileId=DEST,body={"name":"SSSS-native-cfg.zip","mimeType":"application/zip"},
        media_body=MediaFileUpload(str(ARCHIVE),mimetype="application/zip",chunksize=8*1024**2,resumable=True),
        fields="id,name,size,sha256Checksum,parents",supportsAllDrives=True)
    response=None
    start=time.monotonic()
    while response is None:
        status,response=req.next_chunk(num_retries=5)
        if status:
            n=status.resumable_progress;total=ARCHIVE.stat().st_size;speed=n/max(time.monotonic()-start,.01)
            print(f"Private upload {100*n/total:.1f}% | {speed/1024**2:.1f} MiB/s | ETA {(total-n)/max(speed,1):.0f}s",flush=True)
    if int(response["size"])!=ARCHIVE.stat().st_size or response.get("sha256Checksum")!=h.hexdigest():
        raise RuntimeError("Drive upload verification failed")
    print("DRIVE_CFG_ARCHIVE_OK",h.hexdigest(),flush=True)

if __name__=="__main__":
    {"fetch":fetch,"compile":compile_all,"upload":upload}[sys.argv[1]]()
