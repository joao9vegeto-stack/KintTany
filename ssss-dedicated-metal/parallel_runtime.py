"""Build 51. Apply after battle_runtime.

The pinned scheduler runs every guest thread under one baton, so the game's
audio mixer, its job workers and its main loop all shared a single core. The
kit already has a free-run mode (RECOMP_SCHED=parallel) in which workers run
guest code on their own cores and take the baton only for a shim. This overlay
makes that mode usable by this host and removes the remaining needless waits.
"""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Parallel runtime seam {a[:95]}: {s.count(a)}")
    return s.replace(a,b,1)

# Shims that touch only their arguments, guest memory and this thread's own CRT
# cell. They never block, call the guest or own a handle.
PLAIN=("memcpy memmove memset memcmp memchr memcpy_s memmove_s strlen strcmp strncmp strchr strcpy strncpy "
       # A new animation binds its bones by name: ~27,000 of these from a worker, 33 us each with
       # the baton, were the 0.3-1 s freezes of a battle.
       "_stricmp _strcmpi _strnicmp strrchr strstr strcat strncat tolower toupper "
       "rand srand floor ceil fabs fmod sqrt pow exp log log10 sin cos tan asin acos atan atan2 "
       "floorf ceilf fabsf fmodf sqrtf powf expf logf log10f sinf cosf tanf asinf acosf atanf atan2f "
       "_CIsqrt _CIpow _CIexp _CIlog _CIlog10 _CIsin _CIcos _CItan _CIasin _CIacos _CIatan _CIatan2").split()

def imports(k):
    p=k/"runtime/imports.cpp";s=p.read_text()
    # Workers read descriptions while another thread allocates a trampoline:
    # the elements must never move, so reserve the whole address range once.
    s=rep(s,"    static auto *v = new std::vector<Tramp>();\n    return *v;",
"""    static auto *v = [] {
        auto *t = new std::vector<Tramp>();
        t->reserve(TRAMP_MAX);
        return t;
    }();
    return *v;""")
    a="FreeSlot g_free_slots[TRAMP_MAX];"
    s=rep(s,a,a+"""
// SSSS: shims that are safe with or without the baton, by trampoline.
std::atomic<void (*)(X86 *)> g_plain_slots[TRAMP_MAX];
std::set<std::string> &plain_keys() {
    static auto *v = new std::set<std::string>();
    return *v;
}""")
    a="    const Tramp &t = tramps()[idx];\n    auto fi = free_registry().find(key);"
    s=rep(s,a,"""    const Tramp &t = tramps()[idx];
    {
        auto ri = registry().find(key);
        const bool plain = t.fn && t.argc == ARGC_CDECL && plain_keys().count(key) &&
                           ri != registry().end() && ri->second.fn == t.fn;
        g_plain_slots[idx].store(plain ? t.fn : nullptr, std::memory_order_release);
    }
    auto fi = free_registry().find(key);""")
    # An import without a trampoline yet must not dereference index().end().
    a="""        if (ti != index().end())
            free_slot_update(ti->second, k);
        leaf_slot_update(ti->second);
"""
    s=rep(s,a,"""        if (ti != index().end()) {
            free_slot_update(ti->second, k);
            leaf_slot_update(ti->second);
        }
""")
    a="// Every shim assumes the baton, and a guest thread running free (win32.h free run) holds\n"
    s=rep(s,a,"""extern "C" int ssss_import_plain(X86 *c, uint32_t target) {
    const uint32_t idx = (target - TRAMP_BASE) / TRAMP_STRIDE;
    if (idx >= TRAMP_MAX || g_call_observer)
        return 0;
    void (*fn)(X86 *) = g_plain_slots[idx].load(std::memory_order_acquire);
    if (!fn)
        return 0;
    const uint32_t ret_addr = rd32(c->r[R_ESP]);
    fn(c);
    c->r[R_ESP] += 4u;
    c->eip = ret_addr;
    return 1;
}
// 1: done without the baton. 0: the baton is held now; take the ordinary path.
extern "C" int ssss_import_free(X86 *c, uint32_t target) {
    if (imports_dispatch_free(c, target))
        return 1;
    sched_free_run_leave();
    free_fallback_note(target);
    return 0;
}

"""+a)
    a="    // Last: each stands for the shim registered by then."
    s=rep(s,a,"    extern void ssss_plain_init();\n    ssss_plain_init();\n"+a)
    p.write_text(s)
    # integrate.setup appends compat.inc to this file once the CRT is registered.
    p=H.parent/"ssss-host/compat.inc";s=p.read_text()
    if "ssss_register_plain" in s:raise RuntimeError("Parallel runtime applied twice")
    s+="""
static void ssss_register_plain(){
    static const char*const names[]={"""+",".join(f'"{n}"' for n in PLAIN)+"""};
    unsigned published=0;
    for(const char*n:names){
        const std::string k=key_of("msvcr100.dll",n);
        auto it=registry().find(k);
        if(it==registry().end()||!it->second.fn||it->second.argc_stdcall!=ARGC_CDECL)continue;
        plain_keys().insert(k);++published;
        auto ti=index().find(k);
        if(ti!=index().end())free_slot_update(ti->second,k);
    }
    fprintf(stderr,"SSSS_PLAIN_IMPORTS published=%u of %u\\n",published,unsigned(sizeof names/sizeof*names));
}
"""
    p.write_text(s)
    p=H.parent/"ssss-host/integrate.py";s=p.read_text()
    a="ssss_register_locale_numeric();}\\n')"
    s=rep(s,a,"ssss_register_locale_numeric();}\\nvoid ssss_plain_init(){ssss_register_plain();}\\n')")
    compile(s,str(p),"exec");p.write_text(s)

def crt(k):
    declare='#include "crt_internal.h"\n'
    # errno, rand and matherr use the shared per-thread table through cell().
    # A thread's own entry never changes, so cache it; only the first use and
    # the error callback still need the baton.
    p=k/"runtime/crt_core.cpp";s=p.read_text()
    s=rep(s,declare,declare+"uint32_t sched_free_run_leave();\n")
    a="uint32_t cell(X86 *c) {\n"
    s=rep(s,a,"""struct CellCache {
    uint32_t fs = 0, address = 0;
    uint64_t generation = 0;
};
thread_local CellCache cell_cache;
"""+a+"""    if (cell_cache.address && cell_cache.fs == c->fs_base &&
        cell_cache.generation == mem_generation())
        return cell_cache.address;
    sched_free_run_leave();
""")
    a="        wr32(data.address + 8, 1); // MSVC rand's per-thread default seed\n    }\n"
    s=rep(s,a,a+"    cell_cache = {c->fs_base, data.address, data.generation};\n")
    a="void thread_detach(uint32_t teb) {\n"
    s=rep(s,a,a+"    cell_cache = {};\n")
    p.write_text(s)
    p=k/"runtime/crt_math.cpp";s=p.read_text()
    s=rep(s,declare,declare+"uint32_t sched_free_run_leave();\n")
    a="        uint32_t fn=ssss_vc10_matherr();\n"
    s=rep(s,a,"        sched_free_run_leave();\n"+a)
    p.write_text(s)
    # A _beginthreadex body runs inside the runtime's own thread-entry shim,
    # which counts as host code on the stack: no CRT thread ever ran free.
    p=k/"runtime/crt_startup.cpp";s=p.read_text()
    s=rep(s,declare,declare+"uint32_t sched_thread_body_enter(uint32_t start);\nvoid sched_thread_body_leave(uint32_t nest);\n")
    a="    const uint32_t result = guest_call(c, fn, &param, 1);\n    if (cdecl && handle)"
    s=rep(s,a,"""    const uint32_t nest = sched_thread_body_enter(fn);
    const uint32_t result = guest_call(c, fn, &param, 1);
    sched_thread_body_leave(nest);
    if (cdecl && handle)""")
    p.write_text(s)

def scheduler(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    a="// Whether this checkpoint reads the clock to see if the slice is over. A"
    s=rep(s,a,"""// A CRT thread's body, called by its entry shim. Nothing else of the host is on the stack,
// so it may run free; leave takes the baton back for the rest of that shim.
uint32_t sched_thread_body_enter(uint32_t start) {
    const uint32_t nest = t_nest;
    if (sched_parallel()) {
        t_nest = 0;
        sched_parallel_rejoin();
    }
    fprintf(stderr, "SSSS_WORKER_BODY tid=%u start=%08x free=%d\\n", t_id, start,
            int(t_free_run));
    return nest;
}
void sched_thread_body_leave(uint32_t nest) {
    sched_free_run_leave();
    t_nest = nest;
}

"""+a)
    # Guest workers had no QoS class, so iOS could run the baton holder on an
    # efficiency core while everything else waited for it. Keep them just below
    # the main guest and render threads, which are user-interactive.
    a="void *thread_host_main(void *arg) {\n"
    s=rep(s,a,a+"""#ifdef __APPLE__
    pthread_set_qos_class_self_np(QOS_CLASS_USER_INITIATED, 0);
#endif
""")
    # A windowed host's event wait cannot hear the scheduler. The main thread
    # slept there for the whole 50 ms slice while a free worker answered at
    # once, on every frame, and the worker then waited for the baton as well.
    # Beside free runners it only polls events, then waits on its condition
    # variable. The epoch catches a wake-up sent during that poll.
    b="void sched_notify_all_locked() {\n"
    s=rep(s,b,"uint64_t g_sched_wakes = 0; // under g_sched_m: wake-ups sent so far\n"+b+"    ++g_sched_wakes;\n")
    b="void sched_notify_baton_locked() {\n";s=rep(s,b,b+"    ++g_sched_wakes;\n")
    b="void sched_notify_object_locked() {\n";s=rep(s,b,b+"    ++g_sched_wakes;\n")
    s=rep(s,"        const bool awaiting_baton = g_baton != me && !threads()[me]->idle_released;\n",
"""        const bool beside_free = threads()[me]->idle_released;
        const bool awaiting_baton = g_baton != me;
        const uint64_t wakes = g_sched_wakes;
        if (beside_free)
            max_slice = HOST_IDLE_BATON_SLICE; // how soon events are polled again
""")
    s=rep(s,"        if (!awaiting_baton || g_baton == me)\n            return;\n",
"""        if (!awaiting_baton || g_baton == me || (beside_free && wakes != g_sched_wakes))
            return;
""")
    # The game starts one job worker per processor in its affinity mask, and its
    # main thread sleeps until they are done. It was told of a single one.
    b="void k_GetProcessAffinityMask(X86 *c) {\n"
    s=rep(s,b,"""static uint32_t ssss_guest_processors() {
    static const uint32_t n = [] {
        const char *e = recomp_env("GUEST_CPUS");
        const int v = e ? atoi(e) : 1;
        return uint32_t(!sched_parallel() || v < 1 ? 1 : v > 8 ? 8 : v);
    }();
    return n;
}
"""+b)
    s=rep(s,"""        wr32(proc, 1);
    if (sys)
        wr32(sys, 1);
    set_eax(c, 1); // one logical processor: the guest is single threaded here
""","""        wr32(proc, (1u << ssss_guest_processors()) - 1u);
    if (sys)
        wr32(sys, (1u << ssss_guest_processors()) - 1u);
    set_eax(c, 1);
""")
    # The frame limiter (00444850) spins on Sleep(0) and the counter for a third of the
    # main thread's time: heat, and then a slower phone. It sleeps through most of it
    # now; its own loop still decides when the frame is over.
    b="void k_Sleep(X86 *c) {\n"
    s=rep(s,b,"static bool ssss_frame_wait(X86 *c);\n"+b+"    if (ssss_frame_wait(c)) {\n        set_eax(c, 0);\n        return;\n    }\n")
    b="void sched_sleep_ms(uint32_t ms) {\n"
    s=rep(s,b,(H/"frame-wait.inc").read_text()+b)
    # Interlocked* is a full barrier on x86: plain accesses after it may not
    # move before its store either, which an ARM atomic alone permits.
    for n,x in (("Increment","xadd32(arg(c, 0), 1u) + 1u"),("Decrement","xadd32(arg(c, 0), 0xffffffffu) - 1u"),("Exchange","xchg32(arg(c, 0), arg(c, 1))")):
        s=rep(s,f"void k_Interlocked{n}(X86 *c) {{\n    set_eax(c, recomp_lock_{x});\n",
              f"void k_Interlocked{n}(X86 *c) {{\n    set_eax(c, recomp_lock_{x});\n    std::atomic_thread_fence(std::memory_order_seq_cst);\n")
    p.write_text("#ifdef __APPLE__\n#include <pthread.h>\n#include <pthread/qos.h>\n#endif\n"+s)

def presenter(k):
    # The game no longer waits for its own frame to be encoded: as in the kit's
    # browser queue, only the previous one has to be finished.
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a="        if (threaded_ && !pumped_)\n            worker_ ="
    s=rep(s,a,"""        // A native host opts in explicitly; its tests keep presenting in step.
        if (!pumped_ && !recomp_env("D3D9_FRAMES_AHEAD"))
            frames_ahead_ = 0;
"""+a)
    a="    void present_pipelined(uint32_t backbuffer, uint32_t w, uint32_t h) {\n        {"
    s=rep(s,a,"""    // False: there is no presenter frame to defer into, so the caller presents in step.
    bool present_pipelined(uint32_t backbuffer, uint32_t w, uint32_t h) {
        void *stage = host_present_stage_defer ? host_present_stage_defer() : nullptr;
        if (!stage && !pumped_)
            return false;
        {""")
    s=rep(s,"        c.stage = host_present_stage_defer ? host_present_stage_defer() : nullptr;\n","        c.stage = stage;\n")
    a="        filling_->ends_present = true;\n        hand_over();\n"
    s=rep(s,a,a+"        return true;\n")
    s=rep(s,'                    pumped_ ? frames_ahead_ : 0u, pumped_ ? "" : ", in step",',
            '                    frames_ahead_, frames_ahead_ ? "" : ", in step",')
    a="    bool pumped() const {"
    s=rep(s,a,"    bool threaded() const {\n        return threaded_;\n    }\n"+a)
    a="""    if (t->pumped() && t->frames_ahead() && !recomp_ab::old(recomp_ab::PRESENT))
        t->present_pipelined(backbuffer, width, height);
    else
        t->sync("""
    s=rep(s,a,"""    const bool queued = t->threaded() && t->frames_ahead() &&
                        !recomp_ab::old(recomp_ab::PRESENT) &&
                        t->present_pipelined(backbuffer, width, height);
    if (!queued)
        t->sync(""")
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="            if (host_present_stage_texture(t.imported, (int)w, (int)h, (int)guest_w, (int)guest_h,\n"
    s=rep(s,a,"""            if (void *stage = host_d9_take_stage())
                // A pipelined Present: into the frame the game already sealed for it.
                host_present_stage_into(stage, t.imported, (int)w, (int)h, (int)guest_w,
                                        (int)guest_h, cb);
            else if (host_present_stage_texture(t.imported, (int)w, (int)h, (int)guest_w, (int)guest_h,
""")
    p.write_text(s)

def kit(k):
    imports(k);crt(k);scheduler(k);presenter(k)
    shutil.copyfile(H/"parallel-runtime-test.cpp",k/"runtime/tests/ssss_parallel_tests.cpp")
    p=k/"runtime/CMakeLists.txt";s=p.read_text()
    a="add_executable(vector_tests tests/vector_tests.cpp tests/stub_recomp_call.cpp)"
    s=rep(s,a,"""add_executable(ssss_parallel_tests tests/ssss_parallel_tests.cpp tests/stub_recomp_call.cpp)
target_link_libraries(ssss_parallel_tests PRIVATE recomp_platform recomp_runtime_testing)
pop_test_binary(ssss_parallel_tests)
add_test(NAME ssss_parallel_tests COMMAND ssss_parallel_tests WORKING_DIRECTORY ${POP_ROOT})
set_tests_properties(ssss_parallel_tests PROPERTIES LABELS nogame TIMEOUT 60)
"""+a)
    p.write_text(s)
    # On by default on the phone; Documents/ssss-serial.txt restores build 50's mode.
    p=k/"host/sdl/main.cpp";s=p.read_text()
    a='    setenv("RECOMP_AUDIO_FRAMES","512",0);'
    s=rep(s,a,"""    const bool serial=std::ifstream(host_layout().profile_dir+"/ssss-serial.txt").good()||
        std::ifstream(host_layout().profile_dir+"/ssss-serial.txt.txt").good();
    if(!serial){
        setenv("RECOMP_SCHED","parallel",0);
        setenv("RECOMP_D3D9_FRAMES_AHEAD","1",0);
        setenv("RECOMP_GUEST_CPUS","3",0);
    }
    fprintf(stderr,"SSSS_RUNTIME_MODE workers=%s present=%s\\n",serial?"serial":"parallel",serial?"in-step":"pipelined");
"""+a)
    p.write_text(s)
    print("SSSS_PARALLEL_RUNTIME_READY",flush=True)

def native(root):
    p=root/"ssss-host/host_bridge.cpp";s="#include <atomic>\n"+p.read_text()
    # Classify a trampoline's name once, not with two string compares per import.
    a='extern "C" int ssss_host_is_vc10_longjmp(uint32_t a){\n'
    s=rep(s,a,"static std::atomic<uint8_t> ssss_jump_kind[TRAMP_MAX];\n"+a+"""    const uint32_t slot=(a-TRAMP_BASE)/TRAMP_STRIDE;
    if(slot<TRAMP_MAX){
        const uint8_t known=ssss_jump_kind[slot].load(std::memory_order_relaxed);
        if(known)return known==2;
    }
""")
    a='    return n && (!strcmp(n,"MSVCR100.dll!longjmp") || !strcmp(n,"msvcr100.dll!longjmp"));'
    s=rep(s,a,"""    const bool jump=n && (!strcmp(n,"MSVCR100.dll!longjmp") || !strcmp(n,"msvcr100.dll!longjmp"));
    if(n&&slot<TRAMP_MAX)ssss_jump_kind[slot].store(jump?2:1,std::memory_order_relaxed);
    return jump;""")
    a="static void strict(X86*c,uint32_t a){\n"
    s=rep(s,a,'extern "C" int ssss_import_plain(X86*,uint32_t);\nextern "C" int ssss_import_free(X86*,uint32_t);\n'+a+"""    // Both tables hold exact registered handlers only. A thread holding the
    // baton keeps the traced path for its first calls.
    const bool ssss_free=sched_free_running();
    if(ssss_free||trace_imports>=4096u){
        if(!ssss_bridge_span(c->r[R_ESP],4))ssss_bridge_fault("import return slot outside arena",a,c->r[R_ESP]);
        if(ssss_import_plain(c,a))return;
    }
    if(ssss_free&&ssss_import_free(c,a))return;
""")
    a="    static thread_local uint64_t last_poll_ns=0;"
    s=rep(s,a,"    if(sched_free_running())return;\n"+a)
    p.write_text(s)
    print("SSSS_PARALLEL_BRIDGE_READY",flush=True)
