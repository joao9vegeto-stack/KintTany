"""Scoped control-word and conversion repair after the verified AOT restore.
Keep original L_ symbols and original CPU ABI; replace only registry bindings
for re-lifted, compiled and symbol-verified functions. Never claim ext80."""
import bisect,concurrent.futures as cf,json,os,re,shutil,subprocess
from pathlib import Path
OPS={"fldcw","fnstcw","fstcw","fist","fistp","fisttp","frndint"}
# Original Direct3D selects single precision at CreateDevice. The engine then
# evaluates frame numbers as (n*fps)/fps-1 with fps=(1/60)*60, which is exactly
# one only in single precision; in double a sprite frame truncates to n-1.
# Cover functions that use the frame clock or truncate x87 values to integers.
ARITH=re.compile(r"fi?(?:add|sub|mul|div)r?p?$|fsqrt$")
CLOCK_CALLS={0x503f80,0x503fa0,0x504040,0x504050,0x7b7560,0xe6bbf0}
CLOCK_DATA=("0x1a83cf8]","0x1eda830]","0x1eda824]")
# Frame clock, sprite frame setter and sprite frame evaluation.
REQUIRED={0x7b7560,0x541ae0,0x541530}
STORE=re.compile(r"^\*fst\(c, (\d+)\) = (.+?);((?: fpop\(c\);)?)$")
def single(lines):
    out=[]
    for line in lines:
        m=STORE.match(line)
        if not m:raise ValueError("unexpected x87 arithmetic translation: "+line[:80])
        out.append(f"*fst(c, {m[1]}) = ssss_pc(c, {m[2]});{m[3]}")
    return out
def precision_entries(sections,known,md):
    """Entries whose x87 arithmetic feeds the frame clock or an integer."""
    starts=set();sites=[];arith=[]
    for va,raw in sections:
        for addr,size,m,o in md.disasm_lite(raw,va):
            if m in ("call","jmp") and o.startswith("0x"):
                t=int(o,16)
                if m=="call":starts.add(t)
                if t in CLOCK_CALLS:sites.append(addr)
            elif any(x in o for x in CLOCK_DATA):sites.append(addr)
            if ARITH.match(m):arith.append(addr)
    starts=sorted((starts&known)|REQUIRED);flat=sorted(known);arith.sort();found=set(REQUIRED)
    for addr in sites:
        for table in (starts,flat):
            j=bisect.bisect_right(table,addr)-1
            if j<0 or addr-table[j]>8192:continue
            a=table[j];k=bisect.bisect_left(arith,a)
            if k<len(arith) and arith[k]<=max(addr+512,a+512):found.add(a)
    return found
def names(lib):
    s=subprocess.check_output(["xcrun","nm","-gU",str(lib)],text=True)
    return {int(x,16) for x in re.findall(r"\b_SSSS_X87_([0-9A-F]{8})\s*$",s,re.M)}
def control_translate(recovery,original):
    # Shared with the hot relift, whose bodies replace the ones built here.
    precise=getattr(recovery,"x87_precise",None)
    if precise is None:raise RuntimeError("x87 precision entries not selected")
    from capstone.x86_const import X86_OP_MEM
    def translate(i,labels):
        m=i.mnemonic;ops=i.operands
        if m=="fldcw" and ops and ops[0].type==X86_OP_MEM:
            return [f"ssss_set_cw(c,rd16({recovery.lf.addr_expr(i,ops[0])}));"]
        if m in ("fnstcw","fstcw") and ops and ops[0].type==X86_OP_MEM:
            return [recovery.lf.wr(i,ops[0],"ssss_cw(c)")]
        if m in ("fist","fistp","fisttp") and ops and ops[0].type==X86_OP_MEM and ops[0].size in (2,4,8):
            a=recovery.lf.addr_expr(i,ops[0])
            return [f"ssss_fist_store(c,{a},{ops[0].size*8},{int(m=='fisttp')});"+(" fpop(c);" if m!="fist" else "")]
        if m=="frndint":return ["*fst(c,0)=ssss_round_x87(*fst(c,0),(ssss_cw(c)>>10)&3u);"]
        if ARITH.match(m) and recovery.lf.func_start in precise:return single(original(i,labels))
        return original(i,labels)
    return translate
def apply(recovery):
    import integrate as I
    import capstone
    marker=I.R/"x87-overrides.json"
    if marker.exists():
        info=json.loads(marker.read_text())
        if not set(info["addresses"])<=recovery.known or names(recovery.lib)!=set(info["addresses"]):
            raise RuntimeError("Previously repaired x87 archive identity mismatch")
        recovery.x87_precise=set(info["precise"])
        I.write_registry(recovery.known)
        return
    shutil.copyfile(Path(__file__).with_name("x87-control.h"),I.R/"ssss_x87_control.h")
    known=sorted(recovery.known);candidates=set();sites=0;outside=0
    md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32);md.skipdata=True
    for va,raw in recovery.sections:
        for addr,size,mnemonic,operands in md.disasm_lite(raw,va):
            if mnemonic not in OPS:continue
            sites+=1;j=bisect.bisect_right(known,addr)-1
            if j<0 or addr-known[j]>8192:
                outside+=1;continue
            candidates.add(known[j])
            for k in range(max(0,j-2),j):
                if addr-known[k]<=512:candidates.add(known[k])
    print(f"SSSS_X87_CONTROL_CENSUS sites={sites} candidate_entries={len(candidates)} outside={outside}",flush=True)
    precise=precision_entries(recovery.sections,recovery.known,md)
    if not REQUIRED<=recovery.known:raise RuntimeError("Frame clock entries missing from native inventory")
    print(f"SSSS_X87_PRECISION_CENSUS entries={len(precise)} added={len(precise-candidates)}",flush=True)
    candidates|=precise;recovery.x87_precise=precise
    original=recovery.lf.translate
    recovery.lf.translate=control_translate(recovery,original)
    pending=[];rejected={}
    try:
        for j,addr in enumerate(sorted(candidates),1):
            try:
                body,deps=recovery.body(addr)
                # Reject incomplete control flow rather than replace a
                # previously usable entry with an aborting implementation.
                if not any(x in body for x in ("ssss_set_cw(","ssss_cw(","ssss_fist_store(","ssss_round_x87(","ssss_pc(")):
                    raise ValueError("site not reached from candidate root")
                if "AOT_UNSUPPORTED_INSTRUCTION" in body or "AOT_INVALID_FALLTHROUGH" in body or not deps<=recovery.known:
                    raise ValueError("unverified dependency or unsupported instruction")
                old=f"void L_{addr:08X}(CPU*c){{"
                if body.count(old)!=1:raise ValueError("function signature mismatch")
                new=f"void SSSS_X87_{addr:08X}(CPU*c){{"
                # First actual execution marker per thread, not a fake hit.
                new+=f'\nstatic _Thread_local int reported;if(!reported){{reported=1;fprintf(stderr,"SSSS_X87_CONTROL_ENTRY {addr:08x} pc=%u\\n",(unsigned)(ssss_cw(c)>>8)&3u);}}'
                pending.append((addr,body.replace(old,new,1)))
            except Exception as exc:rejected[f"{addr:08x}"]=str(exc)[:180]
            if j%32==0 or j==len(candidates):print(f"X87 control relift {j}/{len(candidates)} | {len(pending)} verified bodies",flush=True)
    finally:recovery.lf.translate=original
    folder=I.R/"x87-control";folder.mkdir(exist_ok=True)
    prefix='#include "cpu.h"\n#include "ssss_cpu_query.h"\n#include "ssss_x87_control.h"\n#include <stdio.h>\n#include <stdlib.h>\nvoid dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'
    def build(batch,tag):
        src=folder/("x87-"+tag+".c");obj=src.with_suffix(".o")
        src.write_text(prefix+"\n".join(s for _,s in batch))
        try:
            p=subprocess.run(recovery.flags+["-c",str(src),"-o",str(obj)],capture_output=True,text=True,timeout=180)
            if p.returncode==0:
                expected={a for a,_ in batch}
                if names(obj)==expected:return [(obj,expected)],[]
                reason="replacement symbol mismatch"
            else:reason="; ".join(x for x in p.stderr.splitlines() if "error:" in x)[:300]
        except subprocess.TimeoutExpired:reason="compiler timeout"
        finally:src.unlink(missing_ok=True)
        if len(batch)>1:
            n=len(batch)//2;left,bad1=build(batch[:n],tag+"a");right,bad2=build(batch[n:],tag+"b");return left+right,bad1+bad2
        return [],[(batch[0][0],reason)]
    groups=[pending[j:j+8] for j in range(0,len(pending),8)]
    objects=[];accepted=set()
    with cf.ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(build,b,str(j)) for j,b in enumerate(groups)]
        for j,f in enumerate(cf.as_completed(jobs),1):
            good,bad=f.result()
            for obj,addrs in good:objects.append(obj);accepted.update(addrs)
            for addr,reason in bad:rejected[f"{addr:08x}"]=reason
            print(f"X87 control compile {j}/{len(groups)} | {len(accepted)} repaired entries",flush=True)
    if not accepted:raise RuntimeError("No validated x87 control/conversion replacement compiled")
    if not REQUIRED<=accepted:
        raise RuntimeError("Frame clock precision repair incomplete: "+str({f"{a:08x}":rejected.get(f"{a:08x}") for a in REQUIRED-accepted}))
    new=I.R/"libssss_x87_control.a";lst=folder/"objects.list"
    lst.write_text("\n".join(str(x) for x in [recovery.lib,*sorted(objects)])+"\n")
    I.run(["xcrun","libtool","-static","-o",str(new),"-filelist",str(lst)])
    if set(I.native_addresses(new))!=recovery.known or names(new)!=accepted:
        raise RuntimeError("Merged x87 archive inventory mismatch")
    info={"instruction_sites":sites,"candidate_entries":len(candidates),"outside_nearest_entry":outside,"precision_entries":len(precise&accepted),"precise":sorted(precise),
          "addresses":sorted(accepted),"rejected":rejected,"preserved_native_entries":len(recovery.known),
          "extended_80bit_arithmetic":False,"full_x87_exception_model":False}
    os.replace(new,recovery.lib)
    marker.write_text(json.dumps(info,indent=2))
    I.write_registry(recovery.known)
    I.report("x87-control-overlay.json",info)
    print(f"SSSS_X87_CONTROL_OVERLAY_READY accepted={len(accepted)} rejected={len(rejected)} baseline={len(recovery.known)}",flush=True)
