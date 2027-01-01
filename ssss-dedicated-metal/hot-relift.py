"""Recompile the measured hot functions in a form the compiler can optimise.

The pinned archive calls an external bounds checker on every guest load and
store, and the compiler must assume each store may change the CPU registers.
Here the check is inline and the CPU pointer is restrict. Same lifter, same
instructions, same bounds and same fault report; original L_ symbols stay in
the archive and only the registry binding changes.
"""
import concurrent.futures as cf,json,os,re,subprocess
from pathlib import Path
LIST="hot-functions.txt"
# Every device of iOS 26 has at least this processor; the default is the one of 2013.
FLAGS=["-O3","-ffp-contract=off","-mcpu=apple-a12"]
# Entries the dispatcher or the gates observe by address keep their own body.
RESERVED={0x0089ab90,0x0089fa20,0x004ad840,0x004fc960,0x009cdc90,0x009e9ac0,0x00c2bfdc,
          0x00c2bef0,0x00c77ab0,0x006f8670,0x00c4b3e0,0x00e79a00,0x00e79a30,0x00e6c5d4}
# A call whose target is known went through the run-time table all the same: a hash, a
# load from a quarter of a megabyte and an indirect jump, millions of times a second.
# Keep the thread's poll count and its trail for a crash, and call the function itself.
DIRECT="""typedef struct {uint32_t seq;struct {uint32_t target,esp,ecx,fs;} ring[32];} SsssTrail;
typedef struct {CPU cpu;SsssTrail*trail;} SsssCaller;
void ssss_native_checkpoint(uint32_t,uint32_t);
static inline __attribute__((always_inline)) void ssss_direct(CPU*c,uint32_t a,void(*f)(CPU*)){
    SsssTrail*const t=((SsssCaller*)c)->trail;const uint32_t n=t->seq;
    t->ring[n&31u].target=a;t->ring[n&31u].esp=c->esp;t->ring[n&31u].ecx=c->ecx;t->ring[n&31u].fs=c->fs_base;
    t->seq=n+1u;
    if(__builtin_expect(((n+1u)&63u)==0,0))ssss_native_checkpoint(a,c->fs_base);
    f(c);
}
"""
CALL=re.compile(r"\bdispatch\(c,\s*0x([0-9a-fA-F]{1,8})u?\);")
def direct(text,targets,used):
    def one(m):
        a=int(m[1],16)
        if a not in targets:return m[0]
        used.add(a);return f"ssss_direct(c,0x{a:08X}u,SSSS_HOT_{a:08X});"
    return CALL.sub(one,text)
def declared(batch):
    names=sorted({x for _,t in batch for x in re.findall(r"ssss_direct\(c,0x([0-9A-F]{8})u",t)})
    return "".join(f"void SSSS_HOT_{x}(CPU*restrict);\n" for x in names)
def parse(text):
    out=[]
    for line in text.splitlines():
        line=line.split("#",1)[0].strip()
        if line:out+=[int(x,16) for x in line.split()]
    return list(dict.fromkeys(out))
def header(text):
    """Inline the arena check of a prepared cpu.h; leave atomics untouched."""
    mark="void *ssss_guest_atomic32(uint32_t);"
    if text.count(mark)!=1 or text.count("void *ssss_guest_ptr(uint32_t,size_t);")!=1:
        raise RuntimeError("Prepared CPU header changed")
    n=text.count("ssss_guest_ptr(a,")
    if n<8:raise RuntimeError("Guest accessors changed")
    text=text.replace("ssss_guest_ptr(a,","ssss_guest_fast(a,")
    return text.replace(mark,mark+r'''
extern uint8_t *g_mem;
__attribute__((noreturn,nothrow,cold)) void ssss_guest_fault_hot(uint32_t,size_t);
/* Same range as the host adapter: 0x10000 <= a and a+n <= GUEST_SIZE. */
static inline __attribute__((always_inline)) void *ssss_guest_fast(uint32_t a,size_t n){
    if(__builtin_expect(a>=0x10000u&&(uint64_t)a+n<=0x20000000ull,1))return g_mem+a;
    ssss_guest_fault_hot(a,n);
}''',1)
# The game's job queue hands work from thread to thread with plain loads and
# stores, which x86 keeps in order and ARM does not.
ORDERED=range(0x004a6f00,0x004aa100)
def ordered(text):
    n=0
    for w in ("8","16","32"):
        for head in (f"static inline uint{w}_t rd{w}(uint32_t a) {{",f"static inline void wr{w}(uint32_t a,uint{w}_t v) {{"):
            if text.count(head)!=1:raise RuntimeError("Guest accessor changed: "+head)
            i=text.index(head);j=text.index("\n",i);line=text[i:j];n+=1
            line=line.replace(" return v; }"," __atomic_thread_fence(__ATOMIC_ACQUIRE); return v; }") if "rd" in head else line.replace("{ ","{ __atomic_thread_fence(__ATOMIC_RELEASE); ",1)
            if "fence" not in line:raise RuntimeError("Guest accessor form changed")
            text=text[:i]+line+text[j:]
    return text
def symbols(lib):
    s=subprocess.check_output(["xcrun","nm","-gU",str(lib)],text=True)
    return {int(x,16) for x in re.findall(r"\b_SSSS_HOT_([0-9A-F]{8})\s*$",s,re.M)}
def rename(body,addr):
    old=f"void L_{addr:08X}(CPU*c){{"
    if body.count(old)!=1:raise ValueError("function signature mismatch")
    return body.replace(old,f"void SSSS_HOT_{addr:08X}(CPU*restrict c){{",1)
def apply(recovery):
    import integrate as I
    from x87_control import REQUIRED,control_translate
    import local_state as S
    marker=I.R/"hot-overrides.json"
    if marker.exists():
        want=set(json.loads(marker.read_text())["addresses"])
        if not want<=recovery.known or symbols(recovery.lib)!=want:raise RuntimeError("Hot archive identity mismatch")
        I.write_registry(recovery.known);return
    wanted=parse(Path(__file__).with_name(LIST).read_text())
    if not wanted:
        print("SSSS_HOT_RELIFT_EMPTY",flush=True);return
    folder=I.R/"hot";folder.mkdir(exist_ok=True)
    (folder/"cpu.h").write_text(header((I.R/"cpu.h").read_text()))
    (folder/"local").mkdir(exist_ok=True)
    (folder/"local/cpu.h").write_text(S.header((folder/"cpu.h").read_text()))
    (folder/"ordered").mkdir(exist_ok=True)
    (folder/"ordered/cpu.h").write_text(ordered((folder/"cpu.h").read_text()))
    # Every known function of the queue, whether measured hot or not.
    queue_code=sorted(a for a in recovery.known if a in ORDERED)
    wanted=list(dict.fromkeys(queue_code+wanted))
    local={}
    original=recovery.lf.translate;recovery.lf.translate=control_translate(recovery,original)
    pending=[];rejected={};seen=set()
    try:
        queue=[(a,0) for a in wanted]
        for addr,depth in queue:
            if addr in seen or addr in RESERVED or addr not in recovery.known:continue
            seen.add(addr)
            try:
                body,deps=recovery.body(addr)
                if any(x in body for x in ("AOT_UNSUPPORTED_INSTRUCTION","AOT_INVALID_FALLTHROUGH")) or not deps<=recovery.known:
                    raise ValueError("unverified dependency or unsupported instruction")
                if addr in REQUIRED and "ssss_pc(" not in body:raise RuntimeError("Hot body lost the frame clock precision")
                pending.append((addr,rename(body,addr)))
                if addr in S.ENTRIES:local[addr]=S.body(body,addr)
                # Direct callees of a hot function are usually warm as well.
                if depth<1:queue+=[(d,depth+1) for d in sorted(deps)]
            except RuntimeError:raise
            except Exception as e:rejected[f"{addr:08x}"]=str(e)[:160]
            if len(seen)%250==0:print(f"Hot relift {len(seen)} | {len(pending)} bodies",flush=True)
    finally:recovery.lf.translate=original
    prefix='#include "cpu.h"\n#include "ssss_cpu_query.h"\n#include "ssss_x87_control.h"\n#include <stdio.h>\n#include <stdlib.h>\nvoid dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'
    i=recovery.flags.index("-O1")
    flags=recovery.flags[:i]+FLAGS+["-I",str(folder)]+recovery.flags[i+1:]
    # Entries with their own handling in the dispatcher never have a hot body (RESERVED).
    targets={a for a,_ in pending};used=set()
    pending=everything=[(a,direct(t,targets,used)) for a,t in pending]
    prefix+=DIRECT
    def build(batch,tag,prefix=prefix,flags=flags,where=folder):
        src=where/f"hot-{tag}.c";obj=src.with_suffix(".o")
        src.write_text(prefix+declared(batch)+"\n".join(s for _,s in batch))
        try:
            p=subprocess.run(flags+["-c",str(src),"-o",str(obj)],capture_output=True,text=True,timeout=240)
            if p.returncode==0:
                want={a for a,_ in batch}
                if symbols(obj)==want:return [(obj,want)],[]
                why="symbol mismatch"
            else:why="; ".join(x for x in p.stderr.splitlines() if "error:" in x)[:300]
        except subprocess.TimeoutExpired:why="compiler timeout"
        finally:src.unlink(missing_ok=True)
        if len(batch)>1:
            n=len(batch)//2;a,x=build(batch[:n],tag+"a",prefix,flags,where);b,y=build(batch[n:],tag+"b",prefix,flags,where);return a+b,x+y
        return [],[(batch[0][0],why)]
    objects=[];accepted=set()
    at=flags.index(str(folder));near=flags[:at]+[str(folder/"local")]+flags[at+1:]
    # A source finds the header beside it first: each form has its own folder.
    for a,text in local.items():
        good,bad=build([(a,text)],f"local-{a:08x}",S.PREFIX+S.copies(),near,folder/"local")
        for obj,addrs in good:objects.append(obj);accepted|=addrs
        # The ordinary hot body below still serves an entry refused here.
        for b,why in bad:print(f"SSSS_LOCAL_STATE_REFUSED {b:08x} {why}",flush=True)
    print("SSSS_LOCAL_STATE entries="+",".join(f"{a:08x}" for a in sorted(accepted)),flush=True)
    pending=[x for x in pending if x[0] not in accepted]
    strict=[x for x in pending if x[0] in ORDERED]
    if strict:
        there=flags[:at]+[str(folder/"ordered")]+flags[at+1:]
        good,bad=build(strict,"ordered",prefix,there,folder/"ordered")
        for obj,addrs in good:objects.append(obj);accepted|=addrs
        if bad:raise RuntimeError("Job queue entry not ordered: "+str(bad)[:400])
    print(f"SSSS_ORDERED_QUEUE entries={len(strict)} of {len(queue_code)}",flush=True)
    pending=[x for x in pending if x[0] not in accepted]
    groups=[pending[j:j+12] for j in range(0,len(pending),12)]
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        for j,(good,bad) in enumerate(pool.map(lambda x:build(x[1],str(x[0])),enumerate(groups)),1):
            for obj,addrs in good:objects.append(obj);accepted|=addrs
            for a,why in bad:rejected[f"{a:08x}"]=why
            if j%20==0 or j==len(groups):print(f"Hot compile {j}/{len(groups)} | {len(accepted)} entries",flush=True)
    # A target whose own hot body was refused: the same name leads to its original body.
    lost=sorted(used-accepted)
    if lost:
        if set(lost)&REQUIRED:raise RuntimeError("Hot body of the frame clock refused")
        # An x87-corrected entry keeps that body.
        fixed=I.R/"x87-overrides.json";fixed=set(json.loads(fixed.read_text())["addresses"]) if fixed.exists() else set()
        bodies=[]
        for a in lost:
            name=f"SSSS_X87_{a:08X}" if a in fixed else f"L_{a:08X}"
            bodies.append((a,f"void {name}(CPU*);\nvoid SSSS_HOT_{a:08X}(CPU*restrict c){{{name}(c);}}"))
        good,bad=build(bodies,"lost")
        for obj,addrs in good:objects.append(obj);accepted|=addrs
        if bad:raise RuntimeError("Direct call target unavailable: "+str(bad)[:400])
    print(f"SSSS_DIRECT_CALLS targets={len(used)} sites={sum(t.count('ssss_direct(c,') for _,t in everything)} through_original={len(lost)}",flush=True)
    if not accepted:raise RuntimeError("No hot function compiled: "+json.dumps(rejected)[:600])
    new=I.R/"libssss_hot.a";lst=folder/"objects.list"
    lst.write_text("\n".join(str(x) for x in [recovery.lib,*objects])+"\n")
    I.run(["xcrun","libtool","-static","-o",str(new),"-filelist",str(lst)])
    if set(I.native_addresses(new))!=recovery.known or symbols(new)!=accepted:raise RuntimeError("Merged hot archive inventory mismatch")
    os.replace(new,recovery.lib)
    info={"listed":len(wanted),"addresses":sorted(accepted),"rejected":rejected}
    marker.write_text(json.dumps(info,indent=2));I.write_registry(recovery.known)
    I.report("hot-relift.json",{**info,"addresses":len(accepted)})
    print(f"SSSS_HOT_RELIFT_READY accepted={len(accepted)} rejected={len(rejected)}",flush=True)
