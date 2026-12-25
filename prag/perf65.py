"""Backport NxNative #4035 (3065f4422) coverage predicate with local A/B control.

Keep Build 49 buffer-lifetime, feedback, LOD and four residency gates intact.
Use the exact upstream interval coverage algorithm on the existing index.
"""
from pathlib import Path

DIRECT=r'''
// NxNative 3065f4422: skip only if every byte is covered by live textures.
// This is vrange_covers from upstream, renamed to avoid a future collision.
static int prag4035_vrange_covers(vrange_tab *t, uintptr_t lo, uintptr_t hi) {
    if (hi <= lo || !t->n) return 0;
    uintptr_t cur = lo;
    while (cur < hi) {
        uintptr_t rhi = 0;
        if (!vrange_find_max(t, cur, NULL, &rhi) || rhi <= cur) return 0;
        cur = rhi;
    }
    return 1;
}
// All calls are under g_mu. Set once per launch; the launcher requires restart.
static int p65_cached_mode=-1;
static int p48_tex_only(uintptr_t lo, uintptr_t hi) {
    if (p65_cached_mode<0) {
        const char *v=getenv("DM_PRAG_4035_CACHED");
        p65_cached_mode=(v && v[0]=='1' && !v[1]);
        MLOG("[prag4035] coverage=%s upstream=3065f4422; cached counters only in local mode",
             p65_cached_mode ? "local-cache" : "upstream-direct");
    }
    if (p65_cached_mode) return p65_cached_tex_only(lo,hi);
    return prag4035_vrange_covers(&g_vtex,lo,hi);
}
'''

def apply(engine,once):
    p=engine/"dm/gfx/nvn/nvn_mtl.m"
    s=p.read_text()
    s=once(s,"static int p48_tex_only(uintptr_t lo, uintptr_t hi) {",
           "static int p65_cached_tex_only(uintptr_t lo, uintptr_t hi) {")
    a="static size_t vtouch_first(uintptr_t lo) {"
    s=once(s,a,DIRECT+"\n"+a)
    assert s.count("static int p48_tex_only(")==1
    assert "prag48_unmap_pages" in s and "p48_complete(p);" in s
    p.write_text(s)
    print("[prag4035] upstream full-coverage predicate; local cache A/B retained",flush=True)
