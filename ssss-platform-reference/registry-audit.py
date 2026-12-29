#!/usr/bin/env python3
"""Read-only named API inventory of the locally supplied Android reference.

The straight-line AArch64 registration scan is a heuristic, not full control
flow analysis. It publishes only names and counts, not code or handler VAs.
No game binary is executed, extracted to the repo, or incorporated.
"""
import argparse, hashlib, json, re, struct, subprocess, tempfile, zipfile
from pathlib import Path

APK_SHA="23838adf587f5934edef0c4eb46decb3fc4d7cc6c43cd7309245bd619854fdac"
EXE_SHA="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"

def inventory(b):
    if b[:6]!=b"\x7fELF\x02\x01" or struct.unpack_from("<H",b,18)[0]!=183:
        raise ValueError("expected AArch64 ELF64")
    off=struct.unpack_from("<Q",b,40)[0]
    ents,n,si=struct.unpack_from("<HHH",b,58)
    if ents!=64 or not 0<si<n or off+n*ents>len(b):raise ValueError("bad sections")
    sec=[struct.unpack_from("<IIQQQQIIQQ",b,off+i*ents) for i in range(n)]
    st=sec[si];names=b[st[4]:st[4]+st[5]]
    def name(s):return names[s[0]:].split(b"\0",1)[0]
    def cstring(a):
        for s in sec:
            if name(s)==b".rodata" and s[3]<=a<s[3]+s[5]:
                start=s[4]+a-s[3]
                x=b[start:min(start+256,s[4]+s[5])].split(b"\0",1)[0]
                try:return x.decode("ascii")
                except UnicodeError:return ""
        return ""
    sym=next(s for s in sec if name(s)==b".dynsym")
    dynstr=sec[sym[6]];ds=b[dynstr[4]:dynstr[4]+dynstr[5]]
    reg=None
    for no,info,other,sh,value,size in struct.iter_unpack("<IBBHQQ",b[sym[4]:sym[4]+sym[5]]):
        if ds[no:no+23].startswith(b"_ZN5win3211RegisterApiE"):reg=value;break
    if not reg:raise ValueError("reference API registry symbol missing")
    entries=set()
    for s in sec:
        if name(s)!=b".text.startup":continue
        regs={}
        for i,(op,) in enumerate(struct.iter_unpack("<I",b[s[4]:s[4]+s[5]])):
            pc=s[3]+4*i;rd=op&31;rn=(op>>5)&31
            if op&0x9f000000==0x90000000:
                imm=((op>>5)&0x7ffff)*4+((op>>29)&3)
                imm-=(1<<21) if imm&(1<<20) else 0
                regs[rd]=(pc&~4095)+(imm<<12)
            elif op&0xffc00000==0x91000000:
                if rn in regs:regs[rd]=regs[rn]+((op>>10)&4095)
                else:regs.pop(rd,None)
            elif op&0xffe0ffe0==0xaa0003e0:
                rm=(op>>16)&31
                if rm in regs:regs[rd]=regs[rm]
                else:regs.pop(rd,None)
            elif op&0xfc000000==0x94000000:
                v=op&0x3ffffff;v-=(1<<26) if v&(1<<25) else 0
                if pc+4*v==reg and all(i in regs for i in (0,1,2)):
                    dll,api=cstring(regs[0]),cstring(regs[1])
                    if dll and api and dll.lower().endswith(".dll") and any(x[2]&4 and x[3]<=regs[2]<x[3]+x[5] for x in sec):
                        entries.add((dll.lower(),api))
                for r in range(19):regs.pop(r,None)
    return entries

def main():
    p=argparse.ArgumentParser()
    p.add_argument("apk",type=Path);p.add_argument("exe",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    for file,expected in ((a.apk,APK_SHA),(a.exe,EXE_SHA)):
        with file.open("rb") as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=expected:raise ValueError("reference identity mismatch")
    print("[1/3] Read the two ARM64 references",flush=True)
    refs={}
    with zipfile.ZipFile(a.apk) as z:
        for n in ("libssss.so","libssss_v80.so"):
            member=z.getinfo("lib/arm64-v8a/"+n)
            if member.file_size>128*1024**2:raise ValueError("reference size")
            refs[n]=inventory(z.read(member))
            print(n,len(refs[n]),flush=True)
    print("[2/3] Compare PE named imports",flush=True)
    output=subprocess.check_output(["objdump","-p",str(a.exe)],text=True)
    dll="";imports=[]
    for line in output.splitlines():
        m=re.search(r"DLL Name: (\S+)",line)
        if m:dll=m[1].lower();continue
        m=re.match(r"\s+[0-9a-f]+\s+<none>\s+[0-9a-f]+\s+(\S+)",line)
        if m and dll:imports.append((dll,m[1]))
    if len(imports)!=474:raise ValueError("unexpected named PE slot count")
    required={n for d,n in imports if d=="steam_api.dll"}
    if len(required)!=18:raise ValueError("unexpected platform import count")
    results={}
    for n,ref in refs.items():
        platform={api for dll,api in ref if dll=="steam_api.dll"}
        results[n]={"named_registry_candidates":len(ref),"platform_registry_candidates":len(platform),
                    "platform_required":len(required),"platform_matched":len(required&platform),
                    "named_pe_matched":sum(x in ref for x in imports)}
    report={"reference_sha256":APK_SHA,"source_sha256":EXE_SHA,"named_pe_slots":len(imports),
            "variants":results,"candidate_catalogs_identical":refs["libssss.so"]==refs["libssss_v80.so"],
            "scope":"heuristic static registration inventory, not implementation or execution coverage",
            "provider_authorization_verified":False,"gameplay_verified":False}
    print("[3/3] Write aggregate report",flush=True)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
