"""Shorten the measured per-call overhead of the native bridge (build 51).

Device log of build 50, battle: ~408k imports/s and ~7M dispatches/s on the
main thread, nearly all imports being uncontended critical sections and
memcpy. Semantics are unchanged: anything unusual takes the ordinary path."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Hot path seam {a[:95]!r}: {s.count(a)}")
    return s.replace(a,b,1)

def kit(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    a="const size_t g_kernel32_free_shim_count ="
    p.write_text(rep(s,a,(H/"hot-imports.inc").read_text()+"\n"+a))
    print("SSSS_HOT_IMPORTS_READY",flush=True)

def bridge(s):
    """aot_bridge.c: cache function pointers, tail-call the plain entries."""
    s=rep(s,"    uint32_t slots[SSSS_DISPATCH_SLOTS];\n",
          "    uint32_t slots[SSSS_DISPATCH_SLOTS];\n    Entry direct[SSSS_DISPATCH_SLOTS];\n")
    # Finding the thread's block cost a call into the system on every guest
    # call. Each guest CPU is created in ssss_aot_enter, on its own thread,
    # and lives there: it carries the address along.
    s=rep(s,"static _Thread_local struct {\n    uint32_t seq;","typedef struct {\n    uint32_t seq;")
    s=rep(s,"} ssss_tls;\n","} SsssThread;\nstatic _Thread_local SsssThread ssss_tls;\ntypedef struct {CPU cpu;SsssThread*thread;} SsssGuestCpu;\n")
    s=rep(s,"{CPU c={0};unpack(&c,w);dispatch(&c,a);pack(w,&c);}",
          "{SsssGuestCpu g={0};CPU*c=&g.cpu;g.thread=&ssss_tls;unpack(c,w);dispatch(c,a);pack(w,c);}")
    s=rep(s,"void dispatch(CPU*c,uint32_t a){",r'''#ifdef SSSS_PORT_SCHED_POLL
// Entries with their own handling in the full path never enter the cache.
static int ssss_plain_entry(uint32_t a){
    switch(a){
    case 0x0089AB90u:case 0x0089FA20u:case 0x004ad840u:case 0x004fc960u:
    case 0x009cdc90u:case 0x009e9ac0u:case 0x00c2bfdcu:case 0x00c77ab0u:
    case 0x006f8670u:case 0x00c4b3e0u:return 0;
    default:return a<0x03000000u&&!g_image_delta;
    }
}
extern uint32_t ssss_hot_call(uint32_t a,uint32_t sp,uint32_t*eax);
// Host address and guest address of every native entry, for the profiler.
size_t ssss_aot_functions(const void***fn,const uint32_t**guest){
    const size_t n=sizeof registry/sizeof registry[0];
    const void**f=malloc(n*sizeof *f);uint32_t*g=malloc(n*sizeof *g);
    if(!f||!g){free(f);free(g);*fn=0;*guest=0;return 0;}
    for(size_t i=0;i<n;++i){f[i]=(const void*)registry[i].fn;g[i]=registry[i].a;}
    *fn=f;*guest=g;return n;
}
static __attribute__((noinline)) void ssss_dispatch_full(CPU*c,uint32_t a);
void dispatch(CPU*c,uint32_t a){
    SsssThread*const t=((SsssGuestCpu*)c)->thread;
    Entry*e=&t->direct[((a*UINT32_C(0x9e3779b1))>>18)&(SSSS_DISPATCH_SLOTS-1u)];
    if(__builtin_expect(e->a==a&&a!=0,1)){
        t->ring[t->seq&31u]=(SsssFaultRecord){a,c->esp,c->ecx,c->fs_base};
        if(__builtin_expect((++t->seq&63u)==0,0))ssss_native_checkpoint(a,c->fs_base);
        e->fn(c);return;
    }
    if(a>=0x03000000u){
        uint32_t eax,pop=ssss_hot_call(a,c->esp,&eax);
        if(pop){
            c->eip=rd32(c->esp);c->esp+=pop;c->eax=eax;
            // Keep the original native poll cadence on import-only loops.
            if((++t->seq&63u)==0)ssss_native_checkpoint(a,c->fs_base);
            return;
        }
    }else if(ssss_plain_entry(a)){
        const size_t i=lookup(a);
        if(i<sizeof registry/sizeof registry[0]&&registry[i].a==a)*e=registry[i];
    }
    ssss_dispatch_full(c,a);
}
static void ssss_dispatch_full(CPU*c,uint32_t a){
#else
void dispatch(CPU*c,uint32_t a){
#endif''')
    return s

def host(s):
    """host_bridge.cpp: keep the bounds check, move its report out of line."""
    i=s.index('extern "C" void* ssss_guest_ptr(uint32_t a,size_t n){')
    j=s.index('abort();}return g_mem+a;}',i)+len('abort();}return g_mem+a;}')
    old=s[i:j]
    cold=rep(old,'extern "C" void* ssss_guest_ptr(uint32_t a,size_t n){if(!g_mem||a<0x10000u||a>GUEST_SIZE||n>GUEST_SIZE-a){',
             '[[noreturn]] static __attribute__((noinline,cold)) void ssss_guest_fault(uint32_t a,size_t n){')
    cold=rep(cold,'abort();}return g_mem+a;}','abort();}')
    s=s[:i]+cold+'''
extern "C" void* ssss_guest_ptr(uint32_t a,size_t n){
    uint8_t*base=g_mem;
    if(__builtin_expect(!base||a<0x10000u||a>GUEST_SIZE||n>GUEST_SIZE-a,0))ssss_guest_fault(a,n);
    return base+a;
}
// Out-of-range access found by the inline check of the relifted functions.
static_assert(GUEST_SIZE==0x20000000u,"inline guest bounds differ from the arena");
extern "C" __attribute__((noreturn,nothrow)) void ssss_guest_fault_hot(uint32_t a,size_t n){ssss_guest_fault(a,n);}
#include "hot-bridge.inc"
#include "guest-profile.inc"'''+s[j:]
    return rep(s,"    SsssDepth entering(native_depth);","    SsssDepth entering(native_depth);\n    SSSS_PROFILE_JOIN();")

def native(root):
    h=root/"ssss-host"
    for n in ("hot-bridge.inc","guest-profile.inc"):shutil.copyfile(H/n,h/n)
    shutil.copyfile(H/"hot-relift.py",h/"hot_relift.py")
    shutil.copyfile(H/"local_state.py",h/"local_state.py")
    shutil.copyfile(H/"hot-functions.txt",h/"hot-functions.txt")
    # A failed stage names its cause in the public run summary.
    p=h/"native_pipeline.py";t=p.read_text()
    c="if __name__ == '__main__':\n"
    t=rep(t,c,"""def report_failure(kind,value,trace):
    import traceback
    text="".join(traceback.format_exception(kind,value,trace))[-3000:]
    print("::error title=SSSS native pipeline::"+text.replace("%","%25").replace("\\n","%0A"),flush=True)
    sys.__excepthook__(kind,value,trace)
"""+c+"    sys.excepthook=report_failure\n")
    compile(t,str(p),"exec");p.write_text(t)
    p=h/"smoke.py";t=p.read_text()
    c="    repair_x87_control(recovery)\n"
    t=rep(t,c,c+"    from hot_relift import apply as relift_hot\n    relift_hot(recovery)\n")
    compile(t,str(p),"exec");p.write_text(t)
    p=h/"integrate.py";t=p.read_text()
    c='    def symbol(a):return f"SSSS_X87_{a:08X}" if a in overrides else f"L_{a:08X}"'
    t=rep(t,c,'''    hot_marker=R/"hot-overrides.json"
    hot=set(json.loads(hot_marker.read_text())["addresses"]) if hot_marker.exists() else set()
    if not hot<=set(addrs):raise RuntimeError("hot registry override outside native inventory")
    def symbol(a):return f"SSSS_HOT_{a:08X}" if a in hot else f"SSSS_X87_{a:08X}" if a in overrides else f"L_{a:08X}"''')
    # Replaced entries are linked under the symbol the registry binds; the
    # linker drops the unused original. Require exactly the bound symbol.
    c="def write_registry(addrs):\n"
    t=rep(t,c,'''def bound_symbol(a):
    """Executable symbol that the native registry binds for a guest entry."""
    for marker,prefix in (("hot-overrides.json","SSSS_HOT"),("x87-overrides.json","SSSS_X87")):
        p=R/marker
        if p.exists() and a in json.loads(p.read_text())["addresses"]:return f"_{prefix}_{a:08X}"
    return f"_L_{a:08X}"
'''+c)
    t=rep(t,'if f"_L_{ep:08X}" not in nm or','nm=set(nm.split())\n    if bound_symbol(ep) not in nm or')
    c='if any(f"_L_{a:08X}" not in nm for a in ('
    i=t.index(c);j=t.index(")):raise RuntimeError(\"Observed device loading root absent",i)
    if t.count(c)!=1:raise RuntimeError("Linked symbol check changed")
    t=t[:i]+"absent=[f\"{a:08x}\" for a in ("+t[i+len(c):j]+") if bound_symbol(a) not in nm]\n    if absent:raise RuntimeError(\"Observed device loading root absent from iOS executable: \"+\" \".join(absent))"+t[t.index("\n",j):]
    # The stand-alone syntax check lacks the arena size that CMake defines.
    c='"-std=c++20","-fsyntax-only",'
    t=rep(t,c,c+'"-DGUEST_SIZE=0x20000000u",')
    # Xcode's diagnostics only reached the job log; name them in the summary too.
    c='"--target","recomp_app","--parallel","3","--","CODE_SIGNING_ALLOWED=NO"],cwd=K)'
    i=t.index(c);j=t.rindex("    run([",0,i)
    if t.count(c)!=1:raise RuntimeError("iOS link seam changed")
    call=t[j+len("    run("):i]+c[:-len(",cwd=K)")]
    t=t[:j]+"""    log=O/"first-frame-ios-link.log"
    with log.open("w") as f:code=subprocess.run("""+call+""",cwd=K,stdout=f,stderr=subprocess.STDOUT).returncode
    text=log.read_text(errors="replace");print(text[-20000:],flush=True)
    if code:
        bad=[x for x in text.splitlines() if re.search(r"error:|Undefined symbol|ld:|duplicate symbol",x)]
        raise RuntimeError("iOS link failed: "+" | ".join(dict.fromkeys(bad))[:2400])
"""+t[i+len(c)+1:]
    compile(t,str(p),"exec");p.write_text(t)
    p=h/"aot_bridge.c";p.write_text(bridge(p.read_text()))
    p=h/"host_bridge.cpp";p.write_text(host(p.read_text()))
    print("SSSS_HOT_DISPATCH_AND_PROFILER_READY",flush=True)
