"""Every effect of the game is built before its first picture. Apply after gpu_cost.

The game creates all its shaders while it starts. What is not known then is how it will
combine them: that list is kept on the phone from run to run, and the package brings the
one recorded in the build machine's own match."""
from pathlib import Path
from gpu_cost import rep
H=Path(__file__).resolve().parent
def warm(k):
    p=k/"host/gpu/d3d9_warm.h";s=p.read_text()
    a="    size_t pending() const;\n"
    s=rep(s,a,a+"    // Jobs ever taken and finished: what is left includes the ones running now.\n    std::atomic<size_t> taken{0}, finished{0};\n")
    a="    void load();\n"
    s=rep(s,a,a+"    void add_from(const std::string &path); // a list that came with the package\n")
    p.write_text(s)
    p=k/"host/gpu/d3d9_warm.cpp";s=p.read_text()
    s=rep(s,"        jobs_.push_back(std::move(job));\n","        jobs_.push_back(std::move(job));\n        ++taken;\n")
    s=rep(s,"        job();\n    }\n","        job();\n        ++self.finished;\n    }\n")
    a="""void Hints::load() {
    if (profile_.empty())
        return;
    std::ifstream file(profile_ + "/d3d9-warm.txt", std::ios::binary);
"""
    s=rep(s,a,"""void Hints::load() {
    if (!profile_.empty())
        add_from(profile_ + "/d3d9-warm.txt");
}
void Hints::add_from(const std::string &path) {
    std::ifstream file(path, std::ios::binary);
""")
    p.write_text(s)
def backend(k):
    p=k/"host/gpu/d3d9_backend.h";s=p.read_text()
    a="    virtual void shader_created(uint64_t, const d9sh::Program &) {}\n"
    s=rep(s,a,a+"    // Effects being built ahead of their first use. Any thread.\n    virtual void building(size_t *done, size_t *total) { *done = *total = 0; }\n")
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    s=rep(s,"std::make_unique<d9warm::Pool>(2);\n            warm_hints_.load();","std::make_unique<d9warm::Pool>(std::clamp(std::thread::hardware_concurrency(), 2u, 6u) - 1);\n            warm_hints_.load();\n            load_brought_hints();")
    s=rep(s,'d9warm::Hints warm_hints_{recomp_env("PROFILE_DIR") ? recomp_env("PROFILE_DIR") : ""};',
      '''d9warm::Hints warm_hints_{recomp_env("EFFECTS_DIR")   ? recomp_env("EFFECTS_DIR")
                              : recomp_env("PROFILE_DIR") ? recomp_env("PROFILE_DIR")
                                                          : ""};''')
    a="    bool ok() const {\n        return utility_ != nil;\n"
    s=rep(s,a,"""    void building(size_t *done, size_t *total) override {
        *total = warm_pool_ ? warm_pool_->taken.load() : 0;
        *done = warm_pool_ ? std::min(*total, warm_pool_->finished.load()) : 0;
    }
    // Says so in the log: a list that is not kept looks like one that is.
    void write_hints() {
        const bool ok = warm_hints_.flush();
        if (!ok || !hints_written_.exchange(true))
            fprintf(stderr, "SSSS_EFFECTS_SAVED ok=%d shaders=%zu combinations=%zu\\n", int(ok),
                    warm_hints_.shaders().size(), warm_hints_.pipelines().size());
    }
    std::atomic<bool> hints_written_{false};
    void load_brought_hints() {
        if (NSString *path = [NSBundle.mainBundle pathForResource:@"effects" ofType:@"txt"])
            warm_hints_.add_from(path.UTF8String);
        fprintf(stderr, "SSSS_EFFECTS known shaders=%zu combinations=%zu\\n", warm_hints_.shaders().size(),
                warm_hints_.pipelines().size());
    }
"""+a)
    s=rep(s,"                warm_hints_.flush();\n","                write_hints();\n")
    a="            case MTLPixelFormatRGBA16Unorm:\n            case MTLPixelFormatR16Float:\n"
    s=rep(s,a,"""            case MTLPixelFormatRGBA8Unorm:
            case MTLPixelFormatR16Unorm:
            case MTLPixelFormatRG16Unorm:
            case MTLPixelFormatRG16Float:
            case MTLPixelFormatRG32Float:
"""+a)
    p.write_text(s)
def late(k):
    """A combination nobody has seen yet must not stop the fight: the phone froze for 0.83 s
    while 30 were built one after the other inside a frame. An object of the scene waits a
    few frames, built on every free processor; the rest of the picture goes on."""
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    s=rep(s,"""        id<MTLFunction> vfn = function(vs_key, vp, variant, false);
        id<MTLFunction> ffn = function(ps_key, pp, variant, true);
        if (!vfn || !ffn) {
            skip("untranslated shader");
            return;
        }
        const uint32_t *rs = d.render_state;
""","""        const uint32_t *rs = d.render_state;
        // Only what is drawn again every frame: solid objects of the scene and their shadows,
        // never a full-screen step, the fight's panel or a small picture made once.
        const bool may_wait = late_ && warm_pool_ && rs[7] && pass_depth_ &&
                              (!pass_color_[0] || pass_color_[0].width >= 1000);
        const auto translated = [&] {
            return function(vs_key, vp, variant, false) && function(ps_key, pp, variant, true);
        };
        if (!may_wait && !translated()) {
            skip("untranslated shader");
            return;
        }
""")
    s=rep(s,"""        id<MTLRenderPipelineState> pso = pipeline(key, d, vp, pp, variant, cf, df);
        if (!pso) {
""","""        id<MTLRenderPipelineState> pso = pipeline(key, d, vp, pp, variant, cf, df, may_wait);
        if (!pso && waiting_) {
            ++late_draws_;
            return;
        }
        if (may_wait && !translated()) {
            skip("untranslated shader");
            return;
        }
        if (!pso) {
""")
    s=rep(s,"const MTLPixelFormat cf[4], MTLPixelFormat df) {\n        key = mix(key, 0x5a3f0000ull + pass_samples_);\n",
            "const MTLPixelFormat cf[4], MTLPixelFormat df,\n                                        bool may_wait) {\n        waiting_ = false;\n        key = mix(key, 0x5a3f0000ull + pass_samples_);\n")
    a="        d9warm::PipelineHint hint;\n        hint.vertex = d.vs_key"
    s=rep(s,a,"""        auto awaited = may_wait ? awaited_.find(key) : awaited_.end();
        if (awaited != awaited_.end()) {
            const auto state = warm_pipelines_.state(awaited->second.entry);
            using S = decltype(warm_pipelines_)::State;
            // A second is more than it takes; after that this draw waits like any other.
            if ((state == S::Queued || state == S::Running) &&
                CACurrentMediaTime() - awaited->second.since < 1.0) {
                waiting_ = true;
                return nil;
            }
            awaited_.erase(awaited);
            may_wait = false;
        }
"""+a)
    a="        auto value = warm_pipelines_.get(\n"
    s=rep(s,a,"""        if (may_wait) {
            const std::string line = hint.line();
            auto build = [this, hint, &vp, &pp] { return compile_pipeline(hint, vp, pp); };
            auto entry = warm_pipelines_.reserve(line, build);
            warm_pipelines_.enqueue(*warm_pool_, line, build);
            const auto state = warm_pipelines_.state(entry);
            using S = decltype(warm_pipelines_)::State;
            if (state == S::Queued || state == S::Running) {
                awaited_[key] = {entry, CACurrentMediaTime()};
                ++late_pipelines_;
                waiting_ = true;
                return nil;
            }
        }
"""+a)
    a="    d9warm::OnceCache<std::shared_ptr<WarmPipeline>> warm_pipelines_;\n"
    s=rep(s,a,a+"""    // Combinations being built while the picture goes on without them.
    struct Awaited {
        d9warm::OnceCache<std::shared_ptr<WarmPipeline>>::Handle entry;
        double since;
    };
    std::unordered_map<uint64_t, Awaited> awaited_;
    const bool late_ = warm_enabled_ && recomp_env("EFFECTS_LATE");
    bool waiting_ = false; // the last pipeline() found its combination still being built
    uint64_t late_pipelines_ = 0, late_draws_ = 0;
""")
    a="            compile_us_.load() / 1000.0);\n"
    s=rep(s,a,a+"""        if (late_)
            fprintf(stderr, "SSSS_EFFECTS_LATE combinations=%llu draws_left_out=%llu\\n",
                    (unsigned long long)late_pipelines_, (unsigned long long)late_draws_);
""")
    p.write_text(s)
def hold(k):
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a="void host_d9_present(uint32_t backbuffer, uint32_t width, uint32_t height) {\n"
    s=rep(s,a,"""#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
extern "C" void ssss_effects_screen(size_t done, size_t total); // total 0 takes it away
#else
static void ssss_effects_screen(size_t, size_t) {
    std::this_thread::sleep_for(std::chrono::milliseconds(20));
}
#endif
// The game has made its shaders and is about to show its first picture. Build them now,
// behind a progress bar, rather than in the middle of a fight.
template <class T> static void build_effects_first(T *t) {
    t->sync([] {}); // the render thread has seen every shader
    const uint64_t from = os_monotonic_ns();
    size_t done = 0, total = 0;
    for (;;) {
        backend()->building(&done, &total);
        const uint64_t ms = (os_monotonic_ns() - from) / 1000000;
        if (done >= total || ms > 240000)
            break;
        if (ms < 400)
            std::this_thread::sleep_for(std::chrono::milliseconds(10)); // too short to be worth a screen
        else
            ssss_effects_screen(done, total);
    }
    ssss_effects_screen(0, 0);
    fprintf(stderr, "SSSS_EFFECTS_READY built=%zu of %zu ms=%llu\\n", done, total,
            (unsigned long long)((os_monotonic_ns() - from) / 1000000));
}
"""+a)
    a="    const uint64_t t0 = os_monotonic_ns();\n    // The earlier phase of an in-run A/B (PRESENT)"
    s=rep(s,a,"    static bool effects_built = false;\n    if (!effects_built) {\n        effects_built = true;\n        build_effects_first(t);\n    }\n"+a)
    if "#include <chrono>" not in s:s="#include <chrono>\n"+s
    if "#include <thread>" not in s:s="#include <thread>\n"+s
    p.write_text(s)
    p=k/"host/sdl/main.cpp";s=p.read_text()
    if "#include <filesystem>" not in s:s="#include <filesystem>\n"+s
    a='    os_setenv("RECOMP_SSSS_MODE",modes[mode]);\n'
    s=rep(s,a,a+(H/"effects-folder.inc").read_text())
    p.write_text(s)
def screen(k):
    p=k/"host/sdl/platform_ui_ios.mm";s=p.read_text()
    a="// Only the window owned by this SDL host, on the UI thread. Do not alter\n"
    s=rep(s,a,r'''// The bar over the launch picture while the game's effects are built.
static void effects_screen(size_t done, size_t total) {
    static UIView *card;
    static UIView *bar;
    static UILabel *count;
    static constexpr CGFloat width = 320;
    if (!total) {
        UIView *old = card;
        card = bar = nil;
        count = nil;
        [UIView animateWithDuration:0.25 animations:^{ old.alpha = 0; }
                         completion:^(BOOL) { [old removeFromSuperview]; }];
        return;
    }
    if (!card) {
        int n = 0;
        SDL_Window **windows = SDL_GetWindows(&n);
        UIWindow *window = n ? (__bridge UIWindow *)SDL_GetPointerProperty(
            SDL_GetWindowProperties(windows[0]), SDL_PROP_WINDOW_UIKIT_WINDOW_POINTER, nullptr) : nil;
        SDL_free(windows);
        UIView *view = window.rootViewController.view;
        if (!view)
            return;
        UIColor *gold = [UIColor colorWithRed:1 green:0.80 blue:0.42 alpha:1];
        card = [[UIView alloc] initWithFrame:CGRectMake((view.bounds.size.width - width) / 2,
                                                        view.bounds.size.height - 96, width, 64)];
        card.autoresizingMask = UIViewAutoresizingFlexibleLeftMargin | UIViewAutoresizingFlexibleRightMargin |
                                UIViewAutoresizingFlexibleTopMargin;
        card.userInteractionEnabled = NO;
        card.backgroundColor = [UIColor colorWithRed:0.03 green:0.03 blue:0.10 alpha:0.78];
        card.layer.cornerRadius = 14;
        UILabel *title = [[UILabel alloc] initWithFrame:CGRectMake(16, 8, width - 90, 20)];
        title.text = @"Preparando os efeitos do jogo";
        title.font = [UIFont systemFontOfSize:14 weight:UIFontWeightSemibold];
        title.textColor = gold;
        count = [[UILabel alloc] initWithFrame:CGRectMake(width - 74, 8, 58, 20)];
        count.textAlignment = NSTextAlignmentRight;
        count.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightSemibold];
        count.textColor = UIColor.whiteColor;
        UILabel *note = [[UILabel alloc] initWithFrame:CGRectMake(16, 27, width - 32, 16)];
        note.text = @"Só demora na primeira vez de cada versão";
        note.font = [UIFont systemFontOfSize:11];
        note.textColor = [UIColor colorWithWhite:1 alpha:0.7];
        UIView *track = [[UIView alloc] initWithFrame:CGRectMake(16, 49, width - 32, 4)];
        track.backgroundColor = [UIColor colorWithWhite:1 alpha:0.18];
        track.layer.cornerRadius = 2;
        bar = [[UIView alloc] initWithFrame:CGRectMake(0, 0, 0, 4)];
        bar.backgroundColor = gold;
        bar.layer.cornerRadius = 2;
        [track addSubview:bar];
        for (UIView *part in @[ title, count, note, track ])
            [card addSubview:part];
        [view addSubview:card];
    }
    const CGFloat part = CGFloat(done) / CGFloat(total);
    bar.frame = CGRectMake(0, 0, (width - 32) * part, 4);
    count.text = [NSString stringWithFormat:@"%d%%", int(part * 100)];
}
// The game's main thread is also the one that owns the screen: let it breathe here.
extern "C" void ssss_effects_screen(size_t done, size_t total) {
    if (NSThread.isMainThread) {
        effects_screen(done, total);
        if (total)
            CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.05, false);
        return;
    }
    dispatch_async(dispatch_get_main_queue(), ^{ effects_screen(done, total); });
    if (total)
        usleep(50000);
}

'''+a)
    if "#include <unistd.h>" not in s:s="#include <unistd.h>\n"+s
    p.write_text(s)
def kit(k):
    warm(k);backend(k);late(k);hold(k);screen(k)
    print("SSSS_EFFECTS_FIRST_READY built before the first picture, remembered on the phone",flush=True)
