#!/usr/bin/env python3
"""Generate two isolated candidate caller bodies; do not alter the AOT archive."""
import argparse, hashlib, json, re, sys
from pathlib import Path
import pefile
from capstone.x86_const import X86_OP_IMM
from scan import EXPECTED

# Bounds verified against the exact PE's instruction boundaries and padding.
CALLERS=[(0x89ab90,0x89abea,0x89aba7,2),(0x89fa20,0x89fc7d,0x89fc0a,2)]
THUNK=0xe6c6d2

def main():
    p=argparse.ArgumentParser()
    p.add_argument("exe",type=Path);p.add_argument("vendor",type=Path)
    p.add_argument("out",type=Path);p.add_argument("report",type=Path)
    a=p.parse_args()
    if hashlib.sha256(a.exe.read_bytes()).hexdigest()!=EXPECTED:
        raise SystemExit("source identity mismatch")
    sys.path.insert(0,str(a.vendor))
    from tools.lift import lift32_cpu as lift
    bodies=[]; report=[]
    with pefile.PE(str(a.exe)) as pe:
        base=pe.OPTIONAL_HEADER.ImageBase
        lift.IMAGE_BASE=base
        read=lambda va,n:pe.get_data(va-base,n)
        lf=lift.Lifter(str(a.exe),pe.OPTIONAL_HEADER.SizeOfImage,read)
        lf.reloc_vas={base+e.rva for b in getattr(pe,"DIRECTORY_ENTRY_BASERELOC",[]) for e in b.entries if e.type==3}
        for start,end,site,retcount in CALLERS:
            raw=read(start,end-start)
            ins=list(lf.md.disasm(raw,start))
            if not ins or ins[-1].address+ins[-1].size!=end or not raw.startswith(b"\x55\x8b\xec"):
                raise ValueError("extent mismatch")
            if read(end,1)!=b"\xcc" or read(start-1,1)!=b"\xcc":
                raise ValueError("function padding changed")
            calls=[i for i in ins if i.address==site and i.mnemonic=="call" and
                   i.operands[0].type==X86_OP_IMM and i.operands[0].imm==THUNK]
            if len(calls)!=1 or sum(i.mnemonic=="ret" for i in ins)!=retcount:
                raise ValueError(f"call or return mismatch at {start:#x}: calls={len(calls)}, returns={[hex(i.address) for i in ins if i.mnemonic=='ret']}, expected={retcount}")
            body=lf.lift_function(raw,start)
            if "RECOMP_TODO(" in body or "extent ends mid-function" in body:
                raise ValueError("unsupported lift")
            # The pinned CPU lifter emits a real x86 return slot. For the
            # inline checkpoint the call/ret pair cancels: esp is unchanged.
            lines=body.splitlines()
            idx=[n for n,line in enumerate(lines) if f"/* {site:08X}: call" in line]
            if len(idx)!=1 or "push32(c," not in lines[idx[0]] or "dispatch(c," not in lines[idx[0]]:
                raise ValueError("unexpected generated call")
            lines[idx[0]]=(f"    if (setjmp(*ssss_checkpoint_arm_vc10(scope,c,rd32(c->esp),rd32(c->esp+4),0x{site+calls[0].size:08X}u,rd32,wr32)) == 0)"
                           " { c->eax=0; } else { ssss_checkpoint_resume(scope,c); }")
            body="\n".join(lines)
            if body.count("return;")!=retcount:
                raise ValueError(f"unexpected tail exit at {start:#x}: generated={body.count('return;')}, expected={retcount}; cannot prove scope lifetime")
            body=body.replace("return;","{ ssss_checkpoint_leave(scope); return; }")
            signature=f"void L_{start:08X}(CPU *c)\n{{"
            if body.count(signature)!=1:raise ValueError("signature changed")
            body=body.replace(signature,f"void SSSS_candidate_{start:08X}(CPU *c)\n{{\n"
                                       "    SsssCheckpoint *const scope=ssss_checkpoint_enter(c);")
            bodies.append(body)
            report.append({"entry":hex(start),"end_exclusive":hex(end),"call":hex(site),
                           "resume":hex(site+calls[0].size),"normal_exits":retcount,
                           "instruction_count":len(ins)})
            print("SSSS_CANDIDATE_LIFT_OK",report[-1],flush=True)
    a.out.write_text('#include <stdlib.h>\n#include "checkpoint.h"\n'
                     'void dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'+"\n\n".join(bodies))
    a.report.write_text(json.dumps({"source_sha256":EXPECTED,"callers":report,
        "candidate_only":True,"archive_modified":False,"registered_imports":0,
        "seh_unwind_verified":False,"gameplay_verified":False},indent=2))
if __name__=="__main__":main()
