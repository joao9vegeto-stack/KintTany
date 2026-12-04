"""Winx-only host hardening, applied after shader-chain verification, before iOS framework build."""
from pathlib import Path

EDITS = [
    ("static id<MTLRenderPipelineState> dev_rps(MTLRenderPipelineDescriptor *d, NSError **out) {\n    plain_compile_begin();", "static id<MTLRenderPipelineState> dev_rps(MTLRenderPipelineDescriptor *d, NSError **out) {\n    // Winx: a failed shader specialization must never reach Metal's fatal descriptor assertion.\n    if (!d.vertexFunction) {\n        if (out) *out = [NSError errorWithDomain:@\"Winx2iOS.Pipeline\" code:1 userInfo:@{NSLocalizedDescriptionKey: @\"Missing vertex function; render pipeline not submitted\"}];\n        MLOG(\"[RED] Winx pipeline: missing vertex function; skipped invalid Metal descriptor\");\n        return nil;\n    }\n    plain_compile_begin();"),
    ("static id<MTLComputePipelineState> dev_cps(id<MTLFunction> f, NSError **out) {\n    plain_compile_begin();", "static id<MTLComputePipelineState> dev_cps(id<MTLFunction> f, NSError **out) {\n    if (!f) {\n        if (out) *out = [NSError errorWithDomain:@\"Winx2iOS.Pipeline\" code:2 userInfo:@{NSLocalizedDescriptionKey: @\"Missing compute function\"}];\n        return nil;\n    }\n    plain_compile_begin();"),
    ("static int arch_capturing(void) { return g_arch_cap && !atomic_load_explicit(&g_arch_cap_off, memory_order_relaxed); }", "// Preserve existing valid archives; stop new captures before Metal exhausts temporary disk space.\nstatic int winx_disk_room(unsigned long long minimum) {\n    NSNumber *free = [NSFileManager.defaultManager attributesOfFileSystemForPath:NSHomeDirectory() error:nil][NSFileSystemFreeSize];\n    return free && free.unsignedLongLongValue >= minimum;\n}\nstatic int winx_archive_room(void) {\n    if (atomic_load(&g_arch_cap_off)) return 0;\n    if (winx_disk_room(2ull * 1024 * 1024 * 1024)) return 1;\n    if (!atomic_exchange(&g_arch_cap_off, 1)) MLOG(\"[Winx] archive capture stopped: under 2 GiB free; existing archives preserved\");\n    return 0;\n}\nstatic int arch_capturing(void) {\n    static _Atomic unsigned int checks;\n    if (!g_arch_cap || atomic_load_explicit(&g_arch_cap_off, memory_order_relaxed)) return 0;\n    return ((atomic_fetch_add(&checks, 1) & 63u) != 0) || winx_archive_room();\n}"),
    ("else if (g_arch_dir) {\n            g_ep = ep_new(); g_arch_cap = g_ep != nil;", "else if (g_arch_dir && winx_archive_room()) {\n            g_ep = ep_new(); g_arch_cap = g_ep != nil;"),
    ("    if (!n) return;\n    int plain = ser_begin();", "    if (!n) return;\n    if (!winx_archive_room()) {\n        atomic_fetch_sub(&g_arch_new, n); atomic_fetch_sub(&g_arch_new_vd, vd);\n        if (ep->compacting) g_compact_bad = 1;\n        return;\n    }\n    int plain = ser_begin();"),
    ("if (!ok) { MLOG(\"[RED] pipeline archive: writing %s failed%s%s\",", "if (!ok) { atomic_store(&g_arch_cap_off, 1); MLOG(\"[Winx] archive writes disabled for this session after serialization failure\"); MLOG(\"[RED] pipeline archive: writing %s failed%s%s\","),
    ("    const char *why = ce ? ce.localizedDescription.UTF8String : \"no error given\";\n    int n = atomic_load(&ep->n);", "    const char *why = ce ? ce.localizedDescription.UTF8String : \"no error given\";\n    if ([ce.localizedDescription containsString:@\"No space left\"] || !winx_archive_room()) {\n        atomic_store(&g_arch_cap_off, 1);\n        MLOG(\"[Winx] archive capture stopped after storage failure\");\n        return;\n    }\n    int n = atomic_load(&ep->n);"),
    ("    if (vf == d.vertexFunction && ff == d.fragmentFunction) return dev_rps(d, e);", "    if (!vf || (d.fragmentFunction && !ff)) {\n        if (e) *e = [NSError errorWithDomain:@\"Winx2iOS.Pipeline\" code:3 userInfo:@{NSLocalizedDescriptionKey: @\"Shader specialization unavailable; pipeline not submitted\"}];\n        return nil;\n    }\n    if (vf == d.vertexFunction && ff == d.fragmentFunction) return dev_rps(d, e);"),
    ("    if (!g_comp4 || (!g_arch_bundle && !g_arch_cap) || atomic_exchange(&g_pre_running, 1)) return -1;", "    if (!g_comp4 || (!g_arch_bundle && !g_arch_cap)) return -1;\n#if TARGET_OS_IPHONE\n    if (!winx_disk_room(5ull * 1024 * 1024 * 1024)) {\n        MLOG(\"[Winx] bulk pipeline prebuild skipped: less than 5 GiB free; compile only requested pipelines\");\n        return -1;\n    }\n#endif\n    if (atomic_load(&g_arch_cap_off) || atomic_exchange(&g_pre_running, 1)) return -1;"),
    ("        if (arch_lookup(m, 0, NULL)) { g_pre_archived++; return 0; }\n        NSError *e = nil; int busy = 0;", "        if (arch_lookup(m, 0, NULL)) { g_pre_archived++; return 0; }\n        if (!arch_capturing()) { g_pre_skipped++; return 0; }\n        NSError *e = nil; int busy = 0;"),
    ("if (atomic_load(&g_warm_stop)) break;   // the process is ending: the pairs left are built at the next start", "if (atomic_load(&g_warm_stop) || atomic_load(&g_arch_cap_off)) break;   // preserve the partial cache; do not continue bulk work after storage/serialization failure"),
    ("while (pre_later_take(&l, 1)) one(l.p);   // then the ones still put back, each once its functions are free: every worker stays until none is left", "while (!atomic_load(&g_arch_cap_off) && pre_later_take(&l, 1)) one(l.p);   // do not drain deferred pairs after capture has stopped"),
    ("if (atomic_load(&g_pre_next) >= n && !g_pre_later_n) [pre_device_stamp(want) writeToFile:stamp atomically:YES encoding:NSUTF8StringEncoding error:nil];", "if (atomic_load(&g_pre_next) >= n && !g_pre_later_n && !atomic_load(&g_arch_cap_off)) [pre_device_stamp(want) writeToFile:stamp atomically:YES encoding:NSUTF8StringEncoding error:nil];"),
    ("if (g_pre_done - done0 == n && !atomic_load(&g_warm_stop)) { atomic_store(&g_sweep_pairs, 1); arch_sweep(); }", "if (g_pre_done - done0 == n && !atomic_load(&g_warm_stop) && !atomic_load(&g_arch_cap_off)) { atomic_store(&g_sweep_pairs, 1); arch_sweep(); }"),
]

def patch_text(text):
    for old, new in EDITS:
        if text.count(old) != 1:
            raise RuntimeError("Winx runtime patch anchor missing or ambiguous: " + old[:100])
        text = text.replace(old, new, 1)
    return text

def apply_runtime_tuning(engine):
    path = Path(engine) / "dm/gfx/nvn/nvn_mtl.m"
    src = path.read_text()
    patched = patch_text(src)
    path.write_text(patched)
    print("[Winx] host-only storage/descriptor/prebuild guards applied; shader inputs unchanged", flush=True)
