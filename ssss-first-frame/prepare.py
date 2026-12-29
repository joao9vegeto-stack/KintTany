"""Keep Windows semantics, deliver focus after HWND creation, and exercise real GPU output."""
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("first-frame seam changed: "+a[:130])
    return s.replace(a,b,1)
def patch(path,edits):
    s=path.read_text()
    for a,b in edits:s=rep(s,a,b)
    path.write_text(s)
def kit(k):
    patch(k/"host/sdl/main.cpp",[
        ("    if (!host_main_window())\n        return; // the guest has no window yet\n    post(WM_ACTIVATEAPP_",'''    if (!host_main_window()) {
        // note_focus has already marked this state as queued. It was NOT
        // delivered; allow after_events to retry when the real HWND exists.
        g_guest_activated = false;
        return;
    }
    fprintf(stderr,"SSSS_FOCUS_DELIVERED hwnd=%08x active=%d\\n",host_main_window(),int(focused));
    post(WM_ACTIVATEAPP_''')
    ])
    patch(k/"host/boot.cpp",[
        ("    if (!g_in_tick && t != g_last_tick_ms) {",'''    // Only the run thread owns the native window. A worker reading the
    // clock must not consume the main thread's event-service timestamp.
    if (boot_on_run_thread() && !g_in_tick && t != g_last_tick_ms) {'''),
        ("    if (!g_in_tick) {\n        g_in_tick = true;\n        boot_tick();\n        g_in_tick = false;\n    }\n    return host_messages_pending();",'''    if (boot_on_run_thread() && !g_in_tick) {
        g_in_tick = true;
        boot_tick();
        g_in_tick = false;
    }
    return host_messages_pending();''')
    ])
    patch(k/"runtime/kernel32.cpp",[
        ("void sched_wait_locked(size_t me, double until, double max_slice) {\n    double now = sched_now();",'''void dump_scheduler_locked(const char *what, size_t me);
void sched_wait_locked(size_t me, double until, double max_slice) {
    double now = sched_now();
    // Already under g_sched_m. Bounded, read-only snapshots of wait state.
    static double next_snapshot = 0.0;
    if (!next_snapshot) next_snapshot = now + 5.0;
    if (now >= next_snapshot) {
        next_snapshot = now + 5.0;
        dump_scheduler_locked("SSSS_SCHED_HEARTBEAT", me);
        for (GuestThread *t : threads()) {
            if (!t->blocked) continue;
            if (t->wait_kind == W_OBJECTS)
                for (uint32_t i = 0; i < t->wait_n && i < MAXIMUM_WAIT_OBJECTS_; ++i)
                    fprintf(stderr,"SSSS_WAIT_OBJECT tid=%u handle=%08x all=%d deadline=%d\\n",
                            t->id,t->wait_h[i],int(t->wait_all),int(t->has_deadline));
            if (t->wait_kind == W_CRITSEC)
                fprintf(stderr,"SSSS_WAIT_CRITSEC tid=%u cs=%08x\\n",t->id,t->wait_cs);
        }
        fflush(stderr);
    }''')
    ])
    patch(k/"host/gpu/d3d9_host.cpp",[
        ("    t->count_present(os_monotonic_ns() - t0);",'''    t->count_present(os_monotonic_ns() - t0);
    static uint64_t presents = 0;
    ++presents;
    if (presents <= 3 || (presents & 127u) == 0) {
        fprintf(stderr,"SSSS_D3D9_PRESENT_RETURN frame=%llu size=%ux%u\\n",
                (unsigned long long)presents,width,height);
        fflush(stderr);
    }
    // CI only. The normal iPhone path never introduces GPU readback stalls.
    if (recomp_env("SSSS_FIRST_FRAME") && (presents <= 8 || presents % 15 == 0)) {
        uint32_t w=0,h=0;
        host_d9_read_presented(nullptr,0,&w,&h);
        if (w && h && w<=8192 && h<=8192 && uint64_t(w)*h*3<=192ull*1024*1024) {
            std::vector<uint8_t> rgb(size_t(w)*h*3);
            if (host_d9_read_presented(rgb.data(),uint32_t(rgb.size()),&w,&h)) {
                uint64_t hash=14695981039346656037ull;
                size_t lit=0, pixels=rgb.size()/3;
                for(size_t i=0;i<rgb.size();i+=3){
                    lit+=rgb[i]>8||rgb[i+1]>8||rgb[i+2]>8;
                    for(unsigned j=0;j<3;++j){hash^=rgb[i+j];hash*=1099511628211ull;}
                }
                fprintf(stderr,"SSSS_REAL_METAL_FRAME frame=%llu width=%u height=%u lit=%zu pixels=%zu hash=%016llx\\n",
                        (unsigned long long)presents,w,h,lit,pixels,(unsigned long long)hash);
                fflush(stderr);
            }
        }
    }''')
    ])
    patch(k/"host/smoke_main.cpp",[
        ("void tick() {\n    TickGuard guard;\n    if (!guard.held)\n        return;",'''void tick() {
    TickGuard guard;
    if (!guard.held)
        return;
    if (recomp_env("SSSS_FIRST_FRAME")) return; // no unrelated game's script or synthetic input'''),
        ("    if (script_pending())\n        sched_input_arrived();\n    return 0;",'''    if (recomp_env("SSSS_FIRST_FRAME")) {
        if (seconds>0) os_sleep_us(uint64_t(seconds*1000000.0));
        return 0;
    }
    if (script_pending())
        sched_input_arrived();
    return 0;'''),
        ("        sched_set_input_queue(script_pending, script_drain);",'''        if (!recomp_env("SSSS_FIRST_FRAME"))
            sched_set_input_queue(script_pending, script_drain);''')
    ])
    print("SSSS_FIRST_FRAME_HOST_OVERLAY_APPLIED",flush=True)
def native():
    p=ROOT/"ssss-host/aot_bridge.c"
    patch(p,[
        ("void dispatch(CPU*c,uint32_t a){",'''#ifdef SSSS_PORT_SCHED_POLL
extern void ssss_native_checkpoint(uint32_t target,uint32_t fs);
#endif
void dispatch(CPU*c,uint32_t a){
#ifdef SSSS_PORT_SCHED_POLL
    // The pinned native archive calls dispatch at dynamic call boundaries.
    // Poll at these boundaries too, not only when entering Win32 imports.
    ssss_native_checkpoint(a,c->fs_base);
#endif''')
    ])
    p=ROOT/"ssss-host/host_bridge.cpp"
    s=p.read_text()
    s=rep(s,'#include "runtime/guest.h"','#include "runtime/guest.h"\n#include "runtime/win32.h"\n#include <chrono>')
    s=rep(s,'static thread_local unsigned trace_imports=0,trace_entries=0;','''static thread_local unsigned trace_imports=0,trace_entries=0;
static thread_local unsigned native_depth=0, native_polls=0, host_import_depth=0;
struct SsssDepth {
    unsigned &depth;
    explicit SsssDepth(unsigned &d):depth(d){++depth;}
    ~SsssDepth(){--depth;}
};
extern "C" void ssss_native_checkpoint(uint32_t target,uint32_t fs){
    // Never yield from a nested native callback or an import with host locks.
    // On the root guest context normal scheduler atomic stretches still apply.
    if(native_depth!=1||host_import_depth||!active||active->fs_base!=fs||
       !sched_is_guest_thread()||(++native_polls&63u)!=0)return;
    if(!sched_holds_baton())return;
    sched_checkpoint();
    if(guest_current_thread_id()==1) (void)host_millis();
    static thread_local auto last=std::chrono::steady_clock::now();
    auto now=std::chrono::steady_clock::now();
    if(now-last>=std::chrono::seconds(5)){
        last=now;
        fprintf(stderr,"SSSS_NATIVE_HEARTBEAT tid=%u target=%08x fs=%08x calls=%u\\n",
                guest_current_thread_id(),target,fs,native_polls);
        fflush(stderr);
    }
}''')
    a='    if(trace_imports++<4096||kind!=1)fprintf(stderr,"[guest-import] %s addr=%08x eip=%08x esp=%08x ecx=%08x class=%d\\n",n?n:"unknown",a,c->eip,c->r[R_ESP],c->r[R_ECX],kind);'
    b='''    static thread_local auto last_sample=std::chrono::steady_clock::now();
    auto now=std::chrono::steady_clock::now();
    bool sample=now-last_sample>=std::chrono::seconds(2);
    if(sample)last_sample=now;
    if(trace_imports++<4096||kind!=1||sample)
        fprintf(stderr,"[guest-import] %s addr=%08x eip=%08x esp=%08x ecx=%08x class=%d tid=%u total=%u\\n",
                n?n:"unknown",a,c->eip,c->r[R_ESP],c->r[R_ECX],kind,guest_current_thread_id(),trace_imports);
    if(sample && n)
        fprintf(stderr,"SSSS_IMPORT_HEARTBEAT tid=%u call=%s\\n",guest_current_thread_id(),n);'''
    s=rep(s,a,b)
    s=rep(s,'extern "C" void ssss_host_import(Wire*w,uint32_t a){','extern "C" void ssss_host_import(Wire*w,uint32_t a){\n    SsssDepth importing(host_import_depth);')
    s=rep(s,'extern "C" void ssss_bridge_enter(X86*c,uint32_t a){','extern "C" void ssss_bridge_enter(X86*c,uint32_t a){\n    SsssDepth entering(native_depth);')
    p.write_text(s)
    p=ROOT/"ssss-host/integrate.py"
    patch(p,[(' target_sources(recomp_app PRIVATE "{HERE/"aot_bridge.c"}" "{HERE/"host_bridge.cpp"}")',' target_sources(recomp_app PRIVATE "{HERE/"aot_bridge.c"}" "{HERE/"host_bridge.cpp"}")\n target_compile_definitions(recomp_app PRIVATE SSSS_PORT_SCHED_POLL=1)')])
    p=ROOT/"ssss-host/smoke.py"
    patch(p,[(" target_compile_definitions(ssss_startup_smoke PRIVATE SSSS_STARTUP_SMOKE=1)"," target_compile_definitions(ssss_startup_smoke PRIVATE SSSS_STARTUP_SMOKE=1 SSSS_PORT_SCHED_POLL=1)")])
    p=ROOT/"ssss-host/package.py";s=p.read_text()
    s=rep(s,'DEST="1w02sCxTSGaeOdK6l9D9UMBNd-Agxfnil"','DEST="1Rw_g5pUSIzBRJLiqimhFFOxzV7hO1pe7"')
    s=rep(s,"SSSS2iOS-metal-shader-test-{","SSSS2iOS-first-frame-test-{")
    s=rep(s,"SSSS2iOS-metal-shader-test.pending","SSSS2iOS-first-frame-test.pending")
    a='    native=json.loads((O/"native-host.json").read_text())'
    s=rep(s,a,'''    first=json.loads((O/"first-frame.json").read_text())
    if first.get("changing_nonblack_d3d9_frames_verified") is not True:
        raise RuntimeError("No real changing D3D9 frames; refuse repeat frozen IPA")
'''+a)
    p.write_text(s)
    for n in ("integrate.py","smoke.py","package.py"):
        q=ROOT/"ssss-host"/n;compile(q.read_text(),str(q),"exec")
    print("SSSS_NATIVE_CHECKPOINT_AND_FIRST_FRAME_GATE_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--native",action="store_true");a=p.parse_args()
    if a.native:native()
    elif a.kit:kit(a.kit)
    else:p.error("Specify --kit or --native")
