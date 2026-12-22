"""Rogue-specific adaptive presentation, without touching guest render targets."""
from pathlib import Path

def replace(path, old, new):
    data=path.read_text()
    if data.count(old)!=1: raise RuntimeError("adaptive patch anchor mismatch: "+str(path)+" "+old[:70])
    path.write_text(data.replace(old,new,1))

GLOBAL_OLD="static UILabel *front_ios_fps_label(void);"
GLOBAL_NEW=r"""static UILabel *front_ios_fps_label(void);
uint64_t mtl_present_count(void);
// Only UIKit's main thread reads/writes this ceiling; no env mutation on render threads.
static int rogue_output_ceiling = 2160;
static BOOL rogue_adaptive_on(void) {
    const char *v = getenv("DM_ROGUE_ADAPTIVE");
    return !v || strcmp(v,"0") != 0;
}
static int rogue_requested_height(void) {
    const char *v = getenv("DM_ROGUE_OUTPUT");
    int h = v ? atoi(v) : 1080;
    return h == 480 || h == 720 || h == 1080 || h == 1440 || h == 2160 ? h : 0;
}
static int rogue_thermal_ceiling(void) {
    NSProcessInfo *p = NSProcessInfo.processInfo;
    if (p.thermalState >= NSProcessInfoThermalStateCritical) return 720;
    if (p.thermalState >= NSProcessInfoThermalStateSerious || p.lowPowerModeEnabled) return 1080;
    return 2160;
}"""
WATCH_OLD="static DmRootVC *g_root;"
WATCH_NEW=r"""static DmRootVC *g_root;
static void rogue_adaptive_watch(DmGameView *view) {
    if (!rogue_adaptive_on()) return;
    rogue_output_ceiling = rogue_thermal_ceiling();
    __block uint64_t last = mtl_present_count();
    __block double stamp = CACurrentMediaTime();
    __block int bad = 0;
    __weak DmGameView *weakView = view;
    [NSTimer scheduledTimerWithTimeInterval:1.0 repeats:YES block:^(NSTimer *timer) {
        DmGameView *game = weakView;
        if (!game) { [timer invalidate]; return; }
        double now = CACurrentMediaTime(), dt = now-stamp;
        uint64_t count = mtl_present_count(), frames = count >= last ? count-last : 0;
        stamp = now; last = count;
        if (!rogue_adaptive_on() || !game.window || game.maxPixelWidth > 0 ||
            UIApplication.sharedApplication.applicationState != UIApplicationStateActive) { bad=0; return; }
        int requested = rogue_requested_height();
        if (!requested) requested = 1080;
        int next = MIN(rogue_output_ceiling, rogue_thermal_ceiling());
        // Never raise the ceiling within a session: avoid repeated scaler allocation and oscillation.
        // Count real presents; ignore startup/paused/background and stalled timer samples.
        const char *f = getenv("DM_FPS_TARGET");
        int target = f ? atoi(f) : 60;
        if (target != 30 && target != 60 && target != 120) target = 60;
        if (rogue_thermal_ceiling() <= 1080) target = MIN(target,60);
        if (dt >= 0.75 && dt <= 1.5 && frames >= 15 && (double)frames/dt < target*0.88) bad++;
        else bad=0;
        if (bad >= 4) {
            int effective = MIN(requested,next);
            if (effective > 1440) next = MIN(next,1440);
            else if (effective > 1080) next = MIN(next,1080);
            else if (target == 120 && effective > 720) next = MIN(next,720);
            bad=0;
        }
        if (next < rogue_output_ceiling) {
            rogue_output_ceiling = next;
            fprintf(stderr,"Rogue2iOS: adaptive presentation ceiling %dp (requested=%dp, measured=%.1f fps, thermal=%ld)\n",
                    next,requested,dt>0?(double)frames/dt:0.0,(long)NSProcessInfo.processInfo.thermalState);
            [game setNeedsLayout];
            [game layoutIfNeeded];
        }
    }];
}"""
DRAW_OLD="    CGSize px = CGSizeMake(self.bounds.size.width * l.contentsScale, self.bounds.size.height * l.contentsScale);"
DRAW_NEW=r"""    CGSize px = CGSizeMake(self.bounds.size.width * l.contentsScale, self.bounds.size.height * l.contentsScale);
    const char *res = getenv("DM_ROGUE_OUTPUT");
    if (self.maxPixelWidth == 0 && res && self.bounds.size.width > 0 && self.bounds.size.height > 0) {
        int requested = rogue_requested_height();
        int h = requested;
        if (rogue_adaptive_on()) {
            rogue_output_ceiling = MIN(rogue_output_ceiling,rogue_thermal_ceiling());
            if (!h && rogue_output_ceiling < 2160) h=1080;
            if (h) h=MIN(h,rogue_output_ceiling);
        }
        if (h) {
            CGFloat aspect = self.bounds.size.width / self.bounds.size.height;
            // Keep even dimensions and honor both limits for portrait/custom viewports.
            CGFloat w = MIN(h * (16.0/9.0), h * aspect);
            px = CGSizeMake(MAX(2,2*floor(w/2)),MAX(2,2*floor(w/aspect/2)));
        }
        if (!CGSizeEqualToSize(l.drawableSize, px)) fprintf(stderr,"Rogue2iOS: present drawable %.0fx%.0f (requested %dp, adaptive %s, guest render resolution unchanged)\n",px.width,px.height,requested,rogue_adaptive_on()?"on":"off");
    }"""
START_OLD="    self.game = [[DmGameView alloc] initWithFrame:self.view.bounds];"
START_NEW=r"""    self.game = [[DmGameView alloc] initWithFrame:self.view.bounds];
    rogue_adaptive_watch(self.game);"""

SWIFT_OLD='        ignoreSaved = env["DM_SAVED_CHOICES"] == "0"'
SWIFT_NEW=r'''        ignoreSaved = env["DM_SAVED_CHOICES"] == "0"
        // Clear only the old performance experiment's overrides once, not saves,
        // controls, language, HDR preference or explicit env.txt overrides.
        if settings.contains(where: { $0.env == "DM_ROGUE_ADAPTIVE" }) &&
            defaults.integer(forKey: "rogue.performanceRevision") < 3 {
            for key in ["DM_FPS_TARGET", "DM_ROGUE_OUTPUT", "DM_NVN_CUT", "DM_PSO_PREBUILD", "DM_PRESENT_UPSCALE", "DM_FPS_HOLD", "DM_FRAMEGEN"] {
                defaults.removeObject(forKey: "launcher." + key)
            }
            defaults.set(3, forKey: "rogue.performanceRevision")
            fputs("Rogue2iOS: migrated old performance choices; saves and controls retained\n", stderr)
        }
        if settings.contains(where: { $0.env == "DM_NVN_PASS_SPLIT" }) &&
            defaults.integer(forKey: "rogue.efficiencyRevision") < 1 {
            if defaults.string(forKey: "launcher.DM_NVN_CUT") == "64" {
                defaults.removeObject(forKey: "launcher.DM_NVN_CUT")
            }
            defaults.set(1, forKey: "rogue.efficiencyRevision")
        }'''

def apply(engine):
    front=Path(engine)/"dm/ios/Sources/front_ios.m"
    for old,new in [(GLOBAL_OLD,GLOBAL_NEW),(WATCH_OLD,WATCH_NEW),(DRAW_OLD,DRAW_NEW),(START_OLD,START_NEW)]:
        replace(front,old,new)
    replace(Path(engine)/"dm/ios/Sources/LauncherSettings.swift",SWIFT_OLD,SWIFT_NEW)
