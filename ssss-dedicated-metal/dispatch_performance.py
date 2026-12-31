"""Reduce measured hot-path overhead without changing game clocks or HRESULTs."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Dispatch performance seam changed: "+a[:150])
    return s.replace(a,b,1)
def kit(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    # The upstream adaptive checkpoint already targets a ~100us interval
    # (maximum stride 1024, drops to 8 on gaps). The native path otherwise
    # takes g_sched_m on EVERY non-leaf import. Retain the original path for
    # a pinned clock and explicit legacy A/B. Forced polls and pending host
    # signals still take the lock immediately in scheduling_checkpoint.
    a='''    if (!g_clock_costly)
        return true;
    const uint32_t n = ++g_checkpoint_calls;'''
    s=rep(s,a,'''    if (!g_clock_costly) {
        if (host_time_source_is_pinned() || RECOMP_UNLIKELY(recomp_ab::old(recomp_ab::STRIDE)))
            return true;
        if (g_baton_wanted.load(std::memory_order_relaxed)>0)
            return true;
        return slice_clock_due_adaptive();
    }
    const uint32_t n = ++g_checkpoint_calls;''')
    # Native dispatch polls already have their own 100us gate. Do not
    # pass them through the adaptive import stride a second time.
    s=rep(s,"static void scheduling_checkpoint(bool force) {",
          "static void scheduling_checkpoint(bool force,bool clock_now=false) {")
    s=rep(s,"    const bool due = force || slice_clock_due();",
          "    const bool due = force || clock_now || slice_clock_due();")
    s=rep(s,"void sched_checkpoint() {\n    scheduling_checkpoint(false);\n}",
          "void sched_checkpoint() {\n    scheduling_checkpoint(false);\n}\nextern \"C\" void ssss_native_scheduler_checkpoint(){scheduling_checkpoint(false,true);}")
    p.write_text(s)
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a=r'''        fprintf(stderr,"SSSS_D3D9_PRESENT_RETURN frame=%llu size=%ux%u\n",
                (unsigned long long)presents,width,height);'''
    # The overlay generator may use a literal escaped slash in its source;
    # at this stage the actual C++ file must contain the standard newline.
    s=rep(s,a,r'''        fprintf(stderr,"SSSS_D3D9_PRESENT_RETURN frame=%llu size=%ux%u mono_ns=%llu\n",
                (unsigned long long)presents,width,height,(unsigned long long)os_monotonic_ns());''')
    p.write_text(s)
    print("SSSS_ADAPTIVE_NATIVE_SCHEDULER_READY",flush=True)
def native(root):
    host=root/"ssss-host"
    shutil.copyfile(H/"dispatch-cache.h",host/"ssss_dispatch_cache.h")
    p=host/"aot_bridge.c";s=p.read_text()
    # collision_batch.apply has already installed the 4096-slot cache.
    a=r'''// The registry is immutable for the lifetime of this native host.
static _Thread_local uint32_t ssss_lookup_cache[4096];
static size_t lookup(uint32_t a){
    const size_t count=sizeof registry/sizeof registry[0];
    const uint32_t slot=((a>>2)^(a>>14))&4095u;
    size_t i=ssss_lookup_cache[slot];
    if(i<count&&registry[i].a==a)return i;
    size_t l=0,h=count;
    while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}
    if(l<count&&registry[l].a==a)ssss_lookup_cache[slot]=(uint32_t)l;
    return l;
}'''
    s=rep(s,a,'''#include "ssss_dispatch_cache.h"
static _Thread_local uint32_t ssss_dispatch_slots[SSSS_DISPATCH_SLOTS];
static size_t lookup(uint32_t a){
    return ssss_dispatch_lookup(registry,sizeof registry/sizeof registry[0],a,ssss_dispatch_slots);
}''')
    p.write_text(s)
    p=host/"host_bridge.cpp";s=p.read_text()
    a='static thread_local unsigned native_depth=0, native_polls=0, host_import_depth=0;'
    s=rep(s,a,'''static thread_local unsigned native_depth=0, host_import_depth=0;
static thread_local uint64_t native_polls=0;''')
    # Keep the existing stride and guest eligibility; move the runtime
    # thread check behind the cheap counter. A 100us gate only skips the
    # extra native-dispatch poll, not any Win32 import, forced backedge,
    # blocking wait, or host signal handling. This also eliminates the
    # duplicate lock in sched_holds_baton on millions of calls.
    s=rep(s,'extern "C" void ssss_native_checkpoint(uint32_t target,uint32_t fs){',
          'extern "C" void ssss_native_scheduler_checkpoint();\nextern "C" void ssss_native_checkpoint(uint32_t target,uint32_t fs){')
    a='''    if(native_depth!=1||host_import_depth||!active||active->fs_base!=fs||
       !sched_is_guest_thread()||(++native_polls&63u)!=0)return;
    if(!sched_holds_baton())return;
    sched_checkpoint();'''
    s=rep(s,a,'''    if(native_depth!=1||host_import_depth||!active||active->fs_base!=fs||
       (++native_polls&63u)!=0||!sched_is_guest_thread())return;
    static thread_local uint64_t last_poll_ns=0;
    const uint64_t poll_ns=os_monotonic_ns();
    if(poll_ns-last_poll_ns<100000u)return;
    if(!sched_holds_baton())return;
    last_poll_ns=poll_ns;
    ssss_native_scheduler_checkpoint();''')
    a='SSSS_NATIVE_HEARTBEAT tid=%u target=%08x fs=%08x calls=%u'
    s=rep(s,a,a.replace("calls=%u","calls=%llu"))
    s=rep(s,'guest_current_thread_id(),target,fs,native_polls);','guest_current_thread_id(),target,fs,(unsigned long long)native_polls);')
    p.write_text(s)
    print("SSSS_DISPATCH_CACHE_AND_NATIVE_POLL_READY",flush=True)
