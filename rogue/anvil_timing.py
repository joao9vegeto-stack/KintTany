"""Rogue v0 Anvil deadline discovery and guarded runtime retune.
The PC structure is corroboration, not an ARM64 address. Never edit signed guest code.
"""
from pathlib import Path
import argparse, hashlib, json, math, os, struct, zipfile
from array import array
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from capstone.arm64 import ARM64_OP_REG, ARM64_OP_MEM, ARM64_OP_IMM
import repack_native as native

BUILD="3def0e36aa8c659218c86f040cba74e0"
ANCHOR=0xd65800
RUN="51005094220"
SHA="c8c3378d76a9da393a3af46fcd3d3b5f0d7a1b54"

def header(p):
    d={}
    for l in p.read_text().splitlines():
        f=l.split()
        if len(f)>=3 and f[0]=="#": d[f[1]]=f[2]
    return d

def sx(v,b): return (v^(1<<(b-1)))-(1<<(b-1))
def adr(w,pc):
    if w&0x9f000000 not in (0x90000000,0x10000000): return None
    imm=sx(((w>>5)&0x7ffff)<<2|((w>>29)&3),21)
    return (w&31, (pc&~4095)+(imm<<12) if w&0x80000000 else pc+imm)
def literal(w,pc):
    if w&0x3b000000==0x18000000:
        return pc+4*sx((w>>5)&0x7ffff,19)
def reg(i,o): return i.reg_name(o.reg) if o.type==ARM64_OP_REG else ""
def mem(i,o):
    return (i.reg_name(o.mem.base),o.mem.disp) if o.type==ARM64_OP_MEM else ("",-1)

def refs(data,text_end,target,width):
    # Conservative PC-relative reference inventory. A second load or materialized
    # address of the literal makes the automatic path ineligible.
    words=array("I"); words.frombytes(data[:text_end&~3])
    import sys
    if sys.byteorder!="little": words.byteswap()
    found=set()
    for k,w in enumerate(words):
        pc=4*k
        if literal(w,pc)==target: found.add(pc)
        v=adr(w,pc)
        if v is None: continue
        rn,base=v
        if base==target and w&0x80000000==0: found.add(pc)
        if not (target-4095 <= base <= target): continue
        for j in range(k+1,min(k+17,len(words))):
            x=words[j]
            # Load/store unsigned immediate, integer or SIMD scalar.
            if x&0x3b000000==0x39000000 and (x>>5)&31==rn:
                scale=(x>>30)&3
                if base+(((x>>10)&4095)<<scale)==target: found.add(j*4)
            # ADD immediate materializing address, including a pointer escape.
            if x&0x7f000000==0x11000000 and (x>>5)&31==rn:
                imm=((x>>10)&4095) << (12 if x&(1<<22) else 0)
                if base+imm==target: found.add(j*4)
            # Stop at return or an unconditional branch.
            if x==0xd65f03c0 or x&0xfc000000==0x14000000: break
    return sorted(found)

def scan(root,out):
    root=Path(root);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    data=(root/"main.patched.bin").read_bytes(); h=header(root/"main.fixups.tsv")
    if h.get("BUILD_ID","").lower()!=BUILD: raise RuntimeError("unexpected main build ID")
    text_end=int(h["TEXT_END"],16)
    ro=int(h["RO_OFF"],16) if "RO_OFF" in h else (text_end+0x3fff)&~0x3fff
    end=int(h["DATA_OFF"],16) if "DATA_OFF" in h else 0
    if not ANCHOR<text_end<=len(data): raise RuntimeError("clock anchor outside main text")
    md=Cs(CS_ARCH_ARM64,CS_MODE_ARM);md.detail=True
    lo=ANCHOR-0x1800;hi=min(text_end,ANCHOR+0x1800)
    ins={}
    for off in range(lo,hi,4):
        i=next(md.disasm(data[off:off+4],off),None)
        if i: ins[off]=i
    lines=["Rogue Anvil ARM64 timing, exact embedded v0 main", "main SHA256 "+hashlib.sha256(data).hexdigest(),
           f"text_end={text_end:#x}, ro={ro:#x}, data_off={end:#x}", "PC reference: deadline +0x70, clock +0x88, mode +0x94; not an ARM64 patch address."]
    for i in ins.values(): lines.append(f"{i.address:08x} {i.bytes.hex()} {i.mnemonic:9} {i.op_str}")
    # Verified against the actual Repack 3 disassembly (run 51018916828).
    # Exact mode-2 block: timer frequency -> float -> period -> deadline.
    expected={0xd65768:"689640b9",0xd6576c:"1f090071",0xd65770:"e1070054",0xd65780:"0001239e",0xd65784:"e8690190",0xd65788:"010d49bd",0xd6578c:"0108211e",0xd65794:"2800399e",0xd65798:"0800088b",0xd657a4:"683a00f9",0xd657e4:"684600f9"}
    if not all(data[p:p+4].hex()==b for p,b in expected.items()): raise RuntimeError("verified v0 mode-2 block identity mismatch")
    site=0x3aa190c
    if not ro<=site<end-3: raise RuntimeError("period is outside read-only guest data")
    actual=struct.unpack_from("<f",data,site)[0]
    lines.append(f"VERIFIED MODE-2 PERIOD {site:#x}: {actual:.10g} (bytes {data[site:site+4].hex()})")
    inventory=refs(data,text_end,site,4)
    lines.append("VERIFIED PERIOD DIRECT XREFS: "+str(list(map(hex,inventory))))
    candidates=[]
    # Only a 64 Hz period in read-only *data*, referenced by a floating load.
    # A literal baked into an instruction is reported but never patched by this route.
    for pc,i in ins.items():
        if i.mnemonic not in ("ldr","ldur") or len(i.operands)!=2: continue
        rd=reg(i,i.operands[0])
        if not rd.startswith(("s","d")): continue
        width=4 if rd[0]=="s" else 8
        op=i.operands[1];addr=None
        if op.type==ARM64_OP_IMM: addr=op.imm
        elif op.type==ARM64_OP_MEM:
            base,disp=mem(i,op)
            for back in range(pc-4,max(lo,pc-48)-1,-4):
                prev=ins.get(back)
                if not prev: break
                if prev.mnemonic in ("adrp","adr") and len(prev.operands)==2 and reg(prev,prev.operands[0])==base and prev.operands[1].type==ARM64_OP_IMM:
                    addr=prev.operands[1].imm+disp;break
                # A different write to the address register invalidates the trace.
                try:
                    if base in [prev.reg_name(x) for x in prev.regs_access()[1]]: break
                except Exception: break
        if addr is None or not (ro<=addr and addr+width<=end and addr%width==0): continue
        v=struct.unpack_from("<f" if width==4 else "<d",data,addr)[0]
        if pc!=0xd65788 or addr!=site or width!=4 or not (14.0<=v<=17.0 or 0.014<=v<=0.017): continue
        # Trace loaded period -> multiply -> integer tick conversion -> add
        # -> deadline store. Require the same object register to access mode,
        # accumulated clock and deadline within this region.
        fmul=None; conv=None; add=None; store=None; obj=None
        for q in range(pc+4,min(hi,pc+4*24),4):
            j=ins.get(q)
            if not j: break
            o=j.operands; rr=[reg(j,x) for x in o]
            if j.mnemonic in ("ret","br","b","bl","blr"): break
            if fmul is None and j.mnemonic=="fmul" and rd in rr[1:]: fmul=rr[0];continue
            if fmul and conv is None and j.mnemonic in ("fcvtzu","fcvtzs") and len(rr)>=2 and rr[1]==fmul and rr[0].startswith("x"): conv=rr[0];continue
            if conv and add is None and j.mnemonic=="add" and conv in rr[1:] and rr[0].startswith("x"): add=rr[0];continue
            if add and j.mnemonic=="str" and len(o)==2 and rr[0]==add:
                base,disp=mem(j,o[1])
                if disp==0x70: store=q;obj=base;break
            # Do not propagate stale register values through an overwrite.
            try:
                writes={j.reg_name(x) for x in j.regs_access()[1]}
                live=add or conv or fmul or rd
                if live in writes: break
            except Exception: break
        if not store:
            lines.append(f"period load {pc:#x} -> {addr:#x}, {v}: no complete deadline dataflow");continue
        near=[j for j in ins.values() if abs(j.address-store)<0x400]
        fields={mem(j,o)[1] for j in near for o in j.operands if o.type==ARM64_OP_MEM and mem(j,o)[0]==obj}
        mode=False
        for j in near:
            if j.mnemonic=="ldr" and len(j.operands)==2 and mem(j,j.operands[1])==(obj,0x94):
                mreg=reg(j,j.operands[0])
                for q in range(j.address+4,j.address+28,4):
                    z=ins.get(q)
                    if z and z.mnemonic=="cmp" and len(z.operands)==2 and reg(z,z.operands[0])==mreg and z.operands[1].type==ARM64_OP_IMM and z.operands[1].imm==2: mode=True
        if not {0x70,0x78,0x88,0x94}<=fields or not mode:
            lines.append(f"deadline candidate {pc:#x}: object fields/mode not corroborated ({sorted(fields)}, mode={mode})");continue
        xrefs=inventory
        lines.append(f"deadline candidate {pc:#x} -> {addr:#x} {v}, store {store:#x}, direct references={list(map(hex,xrefs))}")
        if xrefs!=[pc]: continue
        candidates.append(dict(offset=addr,width=width,old_hex=data[addr:addr+width].hex(),value=v,load=pc,store=store,object_register=obj,main_sha256=hashlib.sha256(data).hexdigest()))
    plan={"build":BUILD,"status":"candidate" if len(candidates)==1 else "unresolved","candidates":candidates,
          "limits":"Static structural candidate only; runtime game speed and performance must be validated."}
    (out/"anvil-plan.json").write_text(json.dumps(plan,indent=2)+"\n")
    (out/"anvil-disassembly.txt").write_text("\n".join(lines)+"\n")
    print("\n".join(lines),flush=True);print(json.dumps(plan,indent=2),flush=True)
    return plan

def apply(engine,plan):
    if plan["status"]!="candidate" or len(plan["candidates"])!=1: raise RuntimeError("no unique Anvil candidate")
    c=plan["candidates"][0]; off=c["offset"]; width=c["width"]; fmt="<f" if width==4 else "<d"
    typ="uint32_t" if width==4 else "uint64_t";old=int.from_bytes(bytes.fromhex(c["old_hex"]),"little")
    new=int.from_bytes(struct.pack(fmt,(1000.0 if c["value"]>1 else 1.0)/120),"little")
    # At runtime check build, segment boundaries and original bits. Change only
    # the data copy, and restore original bits whenever the host leaves native 120.
    code=f'''
static void rogue_anvil_period_tick(int cap) {{
    static module_t *m; static int init, last = -1, disabled;
    if (disabled) return;
    if (!init) {{
        init=1;
        const char *opt=getenv("DM_ROGUE_ANVIL_UNLOCK");
        if (opt && !strcmp(opt,"0")) {{ disabled=1; return; }}
        for (int i=0;i<g_nmod;i++) if (!strcmp(g_mod[i].name,"main") && !strcmp(g_mod[i].build_id,"{BUILD}")) m=&g_mod[i];
        if (!m || {off}ull < m->ro_off || {off+width}ull > m->data_off) {{ disabled=1; LOG("Rogue Anvil: candidate bounds/build refused"); return; }}
    }}
    int high = cap == 120;
    if (last==high) return;
    {typ} *p=({typ} *)(m->base+{off}ull);
    const {typ} old=({typ})0x{old:x}ull, fast=({typ})0x{new:x}ull;
    {typ} cur=__atomic_load_n(p,__ATOMIC_RELAXED);
    if (cur!=old && cur!=fast) {{ disabled=1; LOG("Rogue Anvil: unexpected original period bits; untouched"); return; }}
    if (cur!=(high?fast:old)) {{
        dm_guest_write_prepare(p,sizeof *p);
        __atomic_store_n(p,high?fast:old,__ATOMIC_RELAXED);
    }}
    last=high;
    LOG("Rogue Anvil: deadline period %s; candidate main+0x{off:x}, source verified period, target %d",high?"retuned":"original",high?120:64);
}}
'''
    p=Path(engine)/"dm/gfx/nvn/hle_nvn.c";s=p.read_text()
    anchor="static void high_cap_tick(void) {"
    call="    if (c) fstep_tick(o, c);\n    dm_fps_lock_tick();"
    if s.count(anchor)!=1 or s.count(call)!=1: raise RuntimeError("Anvil host anchor mismatch")
    p.write_text(s.replace(anchor,code+"\n"+anchor,1).replace(call,"    if (c) fstep_tick(o, c);\n    rogue_anvil_period_tick(c);\n    dm_fps_lock_tick();",1))

def main():
    a=argparse.ArgumentParser();a.add_argument("--artifact",type=Path,required=True);a.add_argument("--out",type=Path,required=True);v=a.parse_args()
    v.out.mkdir(parents=True,exist_ok=True)
    ipas=list(v.artifact.rglob("*.ipa"));rs=list(v.artifact.rglob("build-report.json"))
    if len(ipas)!=1 or len(rs)!=1: raise RuntimeError("expected exact source artifact")
    report=json.loads(rs[0].read_text());src=ipas[0]
    if str(report["run_id"])!=RUN or report["github_sha"]!=SHA or report["title_id"]!="010044700DEB0001" or native.sha256(src)!=report["ipa_sha256"]: raise RuntimeError("source identity mismatch")
    patches=v.out/"guest";patches.mkdir(exist_ok=True)
    with zipfile.ZipFile(src) as z:
        binary=v.out/"original-DmIOS";native.extract_member(z,native.BUNDLE+"DmIOS",binary,1500000000)
        native.extract_guest_sections(binary,src,z,patches)
    plan=scan(patches,v.out)
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as f: f.write("candidate="+str(plan["status"]=="candidate").lower()+"\n")
if __name__=="__main__": main()
