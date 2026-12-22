"""Repack 4: separately labeled 60-to-120 interpolation and automatic native timing audit."""
from pathlib import Path
EDITS={
  "dm/gfx/nvn/nvn_mtl.m": [
    [
      "static int fg_on(void); static double fg_fixed_scale(void);",
      "static int fg_on(void); static int fg120_on(void); static double fg_fixed_scale(void);"
    ],
    [
      "    if (!g_present_link_env && want && (tgt == 40 || tgt == 120)) want = 2;   // 3 ticks at 40 fps, 1 at native 120 fps",
      "    if (!g_present_link_env && want && (tgt == 40 || tgt == 120 || (tgt == 60 && fg120_on() && fg_on() && front_screen_max_fps() >= 120))) want = 2;   // 2 ticks for 60 real + 60 interpolated"
    ],
    [
      "if (!(++g_fg_shown % 1800)) MLOG",
      "if (!(++g_fg_shown % (fg120_on() ? 300 : 1800))) MLOG"
    ],
    [
      "    int fgc = fg_on() && !atomic_load_explicit(&g_origin_ll, memory_order_relaxed) && present_crop_rect(raw, crop, cr);\n    int scaled = fgc && fg_shown_size(cr[2], cr[3], &tw, &th);",
      "    // Rogue's GL origin: copy the valid raw rectangle, keeping it bottom-up;\n    // the existing presentation flip still runs. Do not scale the GL snapshot.\n    int ll = atomic_load_explicit(&g_origin_ll, memory_order_relaxed);\n    int fgc = fg_on() && (!ll || fg120_on()) && present_crop_rect(raw, crop, cr);\n    int scaled = fgc && !ll && fg_shown_size(cr[2], cr[3], &tw, &th);"
    ]
  ],
  "dm/gfx/nvn/nvn_fg.inc": [
    [
      "static int g_fg_mode = -1;",
      "static int g_fg_mode = -1;\nstatic int fg120_on(void) {\n    const char *f = getenv(\"DM_FRAMEGEN\"), *t = getenv(\"DM_FPS_TARGET\");\n    return f && atoi(f) == 2 && t && atoi(t) == 60;\n}"
    ],
    [
      "    const char *e = getenv(\"DM_FRAMEGEN\"); int v = e && atoi(e) > 0;\n    int sup = g_q4 != nil;",
      "    const char *e = getenv(\"DM_FRAMEGEN\"); int v = e && atoi(e) > 0;\n    if (e && atoi(e) == 2 && (!fg120_on() || front_screen_max_fps() < 120)) {\n        MLOG(\"Rogue2iOS: 60-to-120 interpolation requires a 60 FPS native target and 120 Hz screen; disabled\"); v = 0;\n    }\n    int sup = g_q4 != nil;"
    ],
    [
      "        MLOG(\"frame generation (DM_FRAMEGEN=1): synthesizes a halfway frame between each two 30 fps presents on the display link\");",
      "        MLOG(\"frame generation: %s (interpolated, not native)\", fg120_on() ? \"60 real + up to 60 synthesized FPS; 120 Hz link\" : \"30 real + up to 30 synthesized FPS\");"
    ],
    [
      "    int gen_period = period > 0.025;\n    int timed = gen_period && g_fg_heap != nil;",
      "    // 60->120 only for an approximately 60 Hz source. Avoid generating for\n    // 30 Hz videos and for already-native 120 Hz. Preserve thermal protection.\n    extern int dm_thermal_now(void);\n    extern int dm_low_power_now(void);\n    int hi = fg120_on();\n    int gen_period = hi ? (period >= 0.015 && period <= 0.020) : period > 0.025;\n    if (hi && (!gen_period || dm_thermal_now() >= 2 || dm_low_power_now())) { g_fg_warm = 0; return; }\n    int timed = gen_period && g_fg_heap != nil;"
    ],
    [
      "if (g_snap[k].gen_ok && !(++g_fg_made % 1800))",
      "if (g_snap[k].gen_ok && !(++g_fg_made % (fg120_on() ? 300 : 1800)))"
    ]
  ],
  "dm/host/hle_thread.c": [
    [
      "static void yield_spin_init(void);\n// Register the main thread",
      "// Low-duty, opt-out sampling of Rogue's high-CPU job worker while native 120 is selected.\n// Uses the upstream suspend/read/resume helper: never formats a stopped thread.\n// Unlike DM_HITCH_DUMP, does not stop all the application's threads on every late frame.\nstatic void *rogue_clock_audit_main(void *unused) {\n    (void)unused; pthread_setname_np(\"rogue timing audit\");\n    const uint64_t start = now_ns(); uint64_t first = 0, last = 0;\n    unsigned n = 0;\n    while (n < 24 && now_ns() - start < 240000000000ull) {\n        struct timespec ts = {0, 137000000}; nanosleep(&ts, NULL);\n        uint64_t p = atomic_load(&dm_present_ns), now = now_ns();\n        if (!p || now < p || now-p > 100000000ull) continue;\n        if (!first) first = now;\n        if (now-first < 3000000000ull || now-last < 700000000ull) continue;\n        hitch_t h; int got = 0;\n        g_lock();\n        for (thr_t *t = g_all; t; t = t->all) {\n            if (!t->started || t->exited || !t->mport || t->host_owned) continue;\n            char nb[64]; const char *name = thr_name(t, nb, sizeof nb);\n            if (name && strstr(name, \"TaskThread1\")) { hitch_grab(t, &h); got = 1; break; }\n        }\n        g_unlock();\n        if (got) {\n            last = now; n++;\n            LOG(\"Rogue2iOS clock audit %u/24: TaskThread1 sample; no game clock or code changed\", n);\n            hitch_log(&h);\n        }\n    }\n    LOG(\"Rogue2iOS clock audit finished (%u samples)\", n);\n    return NULL;\n}\nstatic void rogue_clock_audit_init(void) {\n    const char *f = getenv(\"DM_FPS_TARGET\"), *a = getenv(\"DM_ROGUE_CLOCK_AUDIT\");\n    if (!f || atoi(f) != 120 || (a && !strcmp(a,\"0\"))) return;\n    pthread_t th;\n    if (!pthread_create(&th, NULL, rogue_clock_audit_main, NULL)) pthread_detach(th);\n}\nstatic void yield_spin_init(void);\n// Register the main thread"
    ],
    [
      "    hitch_init();\n    thr_t *t = calloc(1, sizeof *t);",
      "    hitch_init();\n    rogue_clock_audit_init();\n    thr_t *t = calloc(1, sizeof *t);"
    ]
  ]
}
def apply(engine):
    for name,edits in EDITS.items():
        p=Path(engine)/name
        s=p.read_text()
        for old,new in edits:
            if s.count(old)!=1: raise RuntimeError("Rogue timing/FG anchor mismatch: "+name+" "+old[:80])
            s=s.replace(old,new,1)
        p.write_text(s)
