from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Metal validation seam changed: "+a[:130])
    return s.replace(a,b,1)
def patch(p,a,b):
    s=rep(p.read_text(),a,b);p.write_text(s)
    if p.suffix==".py":compile(s,str(p),"exec")
# Last three real runtime targets are mandatory in next recovery.
p=ROOT/"ssss-host/aot_discover.py"
patch(p,"0x009e18f0,0x009df790)","0x009e18f0,0x009df790,0x004aa020,0x0080f970,0x0080f9e0,0x004b6dd0,0x004b80d0)")
p=ROOT/"ssss-first-frame/probe.py"
s=p.read_text()
s=rep(s,'fatal=None;exit_code=None','fatal=None;exit_code=None;stopped_by_probe=False;hold_started=None;alive_after_frame_hold=False')
s=rep(s,'|SSSS_LOCAL_SHUTDOWN:")','|SSSS_LOCAL_SHUTDOWN:|RETURN_ABI_NOT_READY|MSVC C\\+\\+ EH:|smoke: no renderer")')
s=rep(s,'if pixels==w*h and lit>=max(1,pixels//1000) and sig not in seen:','if pixels==w*h and lit>=max(1,pixels//1000) and sig not in seen and (not frames or n>frames[-1]["frame"]):')
s=rep(s,'                if fatal or len(frames)>=3 or proc.poll() is not None:break','''                if fatal or proc.poll() is not None:break
                if len(frames)>=3:
                    if hold_started is None:hold_started=time.monotonic()
                    elif time.monotonic()-hold_started>=5 and len(frames)>=4:
                        alive_after_frame_hold=True
                        stopped_by_probe=True
                        break''')
s=rep(s,'    ok=len(frames)>=3 and not fatal and "GPU backend: metal" in full','    ok=len(frames)>=4 and not fatal and stopped_by_probe and alive_after_frame_hold and exit_code in (-15,-9) and "GPU backend: metal" in full')
s=rep(s,'fatal=fatal,exit_code=exit_code,elapsed_seconds=','fatal=fatal,exit_code=exit_code,stopped_by_probe=stopped_by_probe,alive_after_frame_hold=alive_after_frame_hold,elapsed_seconds=')
p.write_text(s);compile(s,str(p),"exec")
p=ROOT/"ssss-aot-closure/metal-retry.py"
patch(p,'"ssss-asset-ipa/gate.py"','"ssss-metal-validation/preflight.py"')
# Record a bounded TLS ring of actual dispatch targets, without reading
# guest memory or changing CPU values, and dump native backtrace on bad access.
p=ROOT/"ssss-host/aot_bridge.c"
s=p.read_text()
a='void dispatch(CPU*c,uint32_t a){'
s=rep(s,a,'''#ifdef SSSS_PORT_SCHED_POLL
typedef struct {uint32_t target,esp,ecx,fs;} SsssFaultRecord;
static _Thread_local SsssFaultRecord ssss_fault_ring[32];
static _Thread_local uint32_t ssss_fault_seq;
void ssss_fault_trace(void){
    uint32_t n=ssss_fault_seq<32?ssss_fault_seq:32;
    fprintf(stderr,"SSSS_NATIVE_FAULT_TRACE count=%u\\\\n",n);
    for(uint32_t i=0;i<n;++i){
        SsssFaultRecord r=ssss_fault_ring[(ssss_fault_seq-n+i)&31u];
        fprintf(stderr,"SSSS_FAULT_DISPATCH target=%08x esp=%08x ecx=%08x fs=%08x\\\\n",r.target,r.esp,r.ecx,r.fs);
    }
    fflush(stderr);
}
#endif
'''+a+'''
#ifdef SSSS_PORT_SCHED_POLL
    ssss_fault_ring[ssss_fault_seq++&31u]=(SsssFaultRecord){a,c->esp,c->ecx,c->fs_base};
#endif''')
p.write_text(s)
p=ROOT/"ssss-host/host_bridge.cpp"
s=p.read_text()
s=rep(s,'#include <cstdio>','#include <cstdio>\n#if defined(__APPLE__) && defined(SSSS_PORT_SCHED_POLL)\n#include <execinfo.h>\nextern "C" void ssss_fault_trace(void);\n#endif')
# Preserve existing bridge-safety function, whose guest-pointer bounds
# are never relaxed. Insert immediately before the existing fatal diagnostic.
a='fprintf(stderr,"GUEST_MEMORY_FAULT %08x %zu\\n",a,n);'
s=rep(s,a,'''fprintf(stderr,"GUEST_MEMORY_FAULT %08x %zu\\\\n",a,n);
#if defined(__APPLE__) && defined(SSSS_PORT_SCHED_POLL)
    ssss_fault_trace();
    void* frames[48];int count=backtrace(frames,48);
    fprintf(stderr,"SSSS_NATIVE_BACKTRACE frames=%d\\\\n",count);
    backtrace_symbols_fd(frames,count,2);
    fflush(stderr);
#endif
    ''')
p.write_text(s)
# Bind gate digest to the exact final native archive at packaging.
p=ROOT/"ssss-host/package.py"
a='    first=json.loads((O/"first-frame.json").read_text())'
patch(p,a,'''    if gate.get("actual_gpu_validation") is not True or gate.get("ios_archive_sha256")!=sha(R/"libssss_aot.a"):
        raise RuntimeError("Actual Metal validation missing or archive changed")
'''+a)
print("SSSS_METAL_VALIDATION_OVERLAY_APPLIED",flush=True)
