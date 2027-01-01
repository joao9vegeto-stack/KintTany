"""From the finished frame to the eye: an even supply of pictures, the two
counters and the summary of a match. Apply after frame_output_contract."""
from pathlib import Path
import shutil,sys
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Presentation seam changed ({s.count(a)}): "+a[:150])
    return s.replace(a,b,1)
def buffers(k):
    # A third of memmove in a battle: the game rewrites whole vertex buffers that are not
    # marked dynamic every frame, and each lock copied the buffer in and allocated anew.
    # One that keeps being locked keeps its guest copy, within a fixed allowance.
    p=k/"dx/com.h";s=p.read_text()
    a="    uint32_t lock_lo = 0, lock_hi = 0;\n"
    s=rep(s,a,a+"    uint32_t ssss_locks = 0; // closed locks of a buffer not marked dynamic\n    bool ssss_kept = false;  // its `stage` counts against the allowance\n");p.write_text(s)
    p=k/"dx/d3d9.cpp";s=p.read_text()
    a="static void drop_stage(ComObj *o) {\n    if (o->stage) {\n"
    s=rep(s,a,"""static uint32_t ssss_kept_bytes = 0;
static constexpr uint32_t SSSS_KEPT_LIMIT = 24u << 20;
static bool ssss_keeps(ComObj *o) {
    if (o->ssss_kept)
        return true;
    const uint32_t size = (uint32_t)o->blob.size();
    if (++o->ssss_locks < 4 || size > SSSS_KEPT_LIMIT - ssss_kept_bytes)
        return false;
    ssss_kept_bytes += size;
    return o->ssss_kept = true;
}
"""+a+"""        if (o->ssss_kept) {
            ssss_kept_bytes -= (uint32_t)o->blob.size();
            o->ssss_kept = false;
            o->ssss_locks = 0;
        }
""")
    a="            if (!(o->d3d_usage & 0x200u)) // D3DUSAGE_DYNAMIC\n"
    s=rep(s,a,"            if (!(o->d3d_usage & 0x200u) && !ssss_keeps(o)) // D3DUSAGE_DYNAMIC\n")
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="static void ssss_half_test(){\n"
    s=rep(s,a,r'''static void ssss_stage_test(){
    // A static buffer rewritten every frame: same contents as ever, one guest copy.
    const uint32_t dev=device(),out=sc(0x700);
    CHECK(call_method(dev,26,{256,0,0,0,out,0})==0);const uint32_t vb=rd32(out);
    uint32_t kept=0;
    for(uint32_t turn=0;turn<12;++turn){
        const uint32_t at=turn%3==2?64:0,n=turn%3==2?32:0;
        CHECK(call_method(vb,11,{at,n,out,turn&1?0x2000u:0u})==0);const uint32_t p=rd32(out);
        const auto&blob=com_this(vb,IF_D3DVERTEXBUFFER9)->blob;
        for(uint32_t i=0;i<(n?n:256u);++i)wr8(p+i,uint8_t(turn*7+i));
        CHECK(call_method(vb,12,{})==0);
        for(uint32_t i=0;i<(n?n:256u);++i)CHECK(blob[at+i]==uint8_t(turn*7+i));
        if(turn==4)kept=p-at;else if(turn>4)CHECK(p-at==kept);
    }
    call_method(vb,2,{});
}
'''+a)
    a="        ssss_half_test();\n"
    s=rep(s,a,"        ssss_stage_test();\n"+a);p.write_text(s)
def presenter(k):
    h=k/"host"
    for n in ("performance_overlay.h","performance_overlay.cpp"):
        if "PerformanceOverlay" not in (h/n).read_text():raise RuntimeError("Counter source changed")
        shutil.copyfile(H/n,h/n)
    shutil.copyfile(H/"play-stats.h",h/"play-stats.h")
    if not (h/"ssss_paint.h").exists():raise RuntimeError("Launcher drawing not applied")
    p=h/"frame_pacing.h";s=p.read_text()
    a="    std::vector<double> intervals_ms;\n"
    s=rep(s,a,"    double game_gpu_ms = 0;  // the game's own drawing; gpu_ms is only the last step\n"
              "    int heat = 0, goal = 60; // 0 normal .. 3 critical; pictures a second asked for\n"+a);p.write_text(s)
    p=h/"present_frame.h";s=p.read_text()
    a="    double presented_ts = 0, gpu_ts = 0,"
    s=rep(s,a,"    double staged_ts = 0;\n"+a);p.write_text(s)
    p=h/"present_thread.cpp";s=p.read_text()
    s=rep(s,'#include "performance_overlay.h"\n','#include "performance_overlay.h"\n#include "play-stats.h"\n#include "../mods/mods_internal.h"\n#include <ctime>\n')
    a='extern "C" __attribute__((weak)) int host_output_generating(void) {'
    s=rep(s,a,"""extern "C" __attribute__((weak)) double host_game_gpu_ms(void) {
    return 0;
}
extern "C" __attribute__((weak)) double host_game_draws(void) {
    return 0;
}
extern "C" __attribute__((weak)) double host_game_passes(void) {
    return 0;
}
extern "C" __attribute__((weak)) int host_heat(void) {
    return 0;
}
static int ssss_env(const char *name, int other) {
    const char *e = getenv(name);
    return e && *e ? atoi(e) : other;
}
"""+a)
    a="    PerformanceOverlay performance_overlay;\n"
    s=rep(s,a,a+"    PlayStats stats; // mutex held\n    double last_new_ts = -1, saved_at = 0;\n    long long started = (long long)time(nullptr);\n    int heat = 0, heat_top = 0;\n")
    a="                if (!f->repeat && !f->completion_fallback && f->cls == HOST_SCREEN_GAMEPLAY &&\n"
    s=rep(s,a,"""                if (!offscreen && !fake && !f->repeat && !f->completion_fallback)
                    stats.shown(f->presented_ts, f->sealed_ts, f->staged_ts, f->submitted_ts);
"""+a)
    # Each picture a repeat puts on the display delays the next real one by a refresh or
    # two; the display keeps the last picture by itself. Repeat only when the game
    # stands still, for the touch buttons and the counters.
    a="                if (!fake && !repeat_present_due(last_repeat_ts, ts, frame_period))\n                    return;\n"
    s=rep(s,a,a+"                if (!fake && !offscreen && ts - std::max(last_repeat_ts, last_new_ts) < 0.1)\n                    return;\n")
    a="            f->submitted_ts = ts;\n"
    s=rep(s,a,a+"            if (!f->repeat)\n                last_new_ts = ts;\n")
    a="        f.stage_pending = false;\n        s.seal_pending = true;\n"
    s=rep(s,a,"        f.staged_ts = s.now();\n"+a)
    # A frame that is ready a hair early must not wait for a third refresh.
    s=rep(s,"duration_pacing ? period : 0.0","duration_pacing ? period * 0.9 : 0.0")
    # These two threads had no priority at all: in a battle the phone ran them after the
    # game's workers, and the display got three pictures at once and then none for 60 ms.
    a="        pacer = std::thread([this] {\n"
    s=rep(s,a,a+"            os_thread_prefer_performance();\n")
    a="    void run() {\n        {\n            auto synthetic_start"
    s=rep(s,a,"    void run() {\n        os_thread_prefer_performance();\n        {\n            auto synthetic_start")
    a="                    if (const double shown = host_output_fps(); shown > 0)\n"
    s=rep(s,a,"                    snapshot.heat = heat;\n                    snapshot.game_gpu_ms = host_game_gpu_ms();\n"+a)
    a="""                int hud_mode=mods_display_overlay();
                if(const char*requested=getenv("RECOMP_SSSS_HUD"))hud_mode=(*requested=='1')?1:0;"""
    s=rep(s,a,"""                static const int ssss_goal = ssss_env("RECOMP_SSSS_GOAL", 60);
                static const bool ssss_simple = ssss_env("RECOMP_SSSS_HUD_SIMPLE", 0) == 1;
                snapshot.goal = ssss_goal;
                if (ssss_simple)
                    performance_overlay.draw_simple(device, cb, drawable, drawable_desc.width,
                                                    drawable_desc.height, snapshot, ts, ssss_goal);
"""+a)
    a="            commit_present(f, drawable, cb);\n"
    s=rep(s,a,a+"            keep_record(ts);\n")
    a="    // One wake per refresh, on the device clock. Replaces CVDisplayLink: it\n"
    s=rep(s,a,"""    // Once a second at most: the log line and the summary for the launcher.
    void keep_record(double ts) {
        if (offscreen || fake || ts - saved_at < 1)
            return;
        saved_at = ts;
        heat = host_heat();
        heat_top = std::max(heat_top, heat);
        std::string line, summary;
        {
            std::lock_guard lock(mutex);
            line = stats.line(ts, drops);
            if (!line.empty())
                summary = stats.summary(started, ssss_env("RECOMP_SSSS_MODE", 2),
                                        ssss_env("RECOMP_SSSS_GOAL", 60) / 60,
                                        ssss_env("RECOMP_SSSS_HDR", 0), heat_top);
        }
        if (line.empty())
            return;
        fprintf(stderr, "%s game_gpu=%.1f draws=%.0f passes=%.0f heat=%d\\n", line.c_str(),
                host_game_gpu_ms(), host_game_draws(), host_game_passes(), heat);
        const std::string path = std::string(mods_overlay_profile_dir()) + "/ssss-last-session.txt";
        if (FILE *out = fopen((path + ".tmp").c_str(), "wb")) {
            const bool ok = fwrite(summary.data(), 1, summary.size(), out) == summary.size();
            if (fclose(out) == 0 && ok)
                rename((path + ".tmp").c_str(), path.c_str());
        }
    }
"""+a)
    p.write_text(s)
    # GPU time of the game's own drawing, smoothed, for the counter.
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="        const uint64_t gpu_us = gpu_us_.exchange(0);\n"
    s=rep(s,a,"        const uint64_t gpu_total = gpu_us_.load(), gpu_us = gpu_total - gpu_reported_;\n        gpu_reported_ = gpu_total;\n")
    a="    std::atomic<uint64_t> gpu_us_{0};"
    s=rep(s,a,"    uint64_t gpu_reported_ = 0, gpu_frame_ = 0, draws_frame_ = 0, passes_frame_ = 0;\n"+a)
    a="    void present(uint32_t backbuffer, uint32_t w, uint32_t h) override {\n"
    s=rep(s,a,a+"""        {
            const uint64_t total = gpu_us_.load();
            g_game_gpu_ms = g_game_gpu_ms + ((total - gpu_frame_) / 1e3 - g_game_gpu_ms) * 0.06;
            g_game_draws = g_game_draws + (double(draws_ - draws_frame_) - g_game_draws) * 0.06;
            g_game_passes = g_game_passes + (double(passes_frame_) - g_game_passes) * 0.06;
            draws_frame_ = draws_;
            passes_frame_ = 0;
            gpu_frame_ = total;
        }
""")
    marker="#include \"../../../platform/ab_phase.h\"\n"
    lines=s.split("\n");at=max(i for i,l in enumerate(lines[:80]) if l.startswith(("#include","#import")))
    depth=0
    for l in lines[:at+1]:
        if l.startswith("#if"):depth+=1
        elif l.startswith("#endif"):depth-=1
    if depth:raise RuntimeError("Metal renderer includes changed")
    lines.insert(at+1,'static std::atomic<double> g_game_gpu_ms{0}, g_game_draws{0}, g_game_passes{0};\nextern "C" double host_game_gpu_ms(void) { return g_game_gpu_ms.load(); }\nextern "C" double host_game_draws(void) { return g_game_draws.load(); }\nextern "C" double host_game_passes(void) { return g_game_passes.load(); }')
    s="\n".join(lines)
    a="        enc_ = [cmd_ renderCommandEncoderWithDescriptor:rp];\n        es_ = EncoderState{};\n"
    s=rep(s,a,"        ++passes_frame_;\n"+a)
    # Most of a frame's GPU time is in the game's pixel shaders. `Relaxed` is what Metal
    # uses on Apple chips unless told otherwise: infinities and NaN keep the meaning the
    # D3D9 code relies on, only the order of operations is free. Vertex shaders stay `Safe`,
    # so passes that draw the same geometry twice still agree on every depth.
    s=rep(s,"                opts.mathMode = MTLMathModeSafe;\n","                opts.mathMode = pixel ? MTLMathModeRelaxed : MTLMathModeSafe;\n")
    p.write_text(s)
def settings(k):
    p=k/"host/sdl/main.cpp";s=p.read_text()
    a="    int format=0;\n"
    s=rep(s,a,"    int format=0,simple=1;\n")
    a="    fps=std::clamp(fps,0,2);\n"
    s=rep(s,a,"    if(format>=3&&!(settings>>simple))simple=1;\n"+a)
    a='    os_setenv("RECOMP_SSSS_HUD",hud?"1":"0");\n'
    s=rep(s,a,a+'    os_setenv("RECOMP_SSSS_HUD_SIMPLE",simple?"1":"0");\n    os_setenv("RECOMP_SSSS_GOAL",fps==0?"30":fps==2?"120":"60");\n')
    s=rep(s,'        setenv("RECOMP_GUEST_CPUS","3",0);\n','        setenv("RECOMP_GUEST_CPUS","3",0);\n        setenv("RECOMP_FREE_RUN_STATS","1",0); // which calls still need the baton\n')
    # Leaving the launcher has to end the app: on iOS main() returning does not.
    a="            if (chosen.empty())\n                return 2;\n"
    s=rep(s,a,"            if (chosen.empty()) {\n#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\n                platform_ui_process_exit(0);\n#endif\n                return 2;\n            }\n")
    p.write_text(s)
def kit(k):
    buffers(k);presenter(k);settings(k)
    sys.path.insert(0,str(H.parent/"launcher"))
    from sky import kit as sky
    sky(k)
    print("SSSS_PRESENTATION_READY counters, match summary, even pictures",flush=True)
