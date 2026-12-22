"""Reduce per-frame GPU submission/attachment overhead; retain exact guest and shaders."""
from pathlib import Path
EDITS={
  "dm/gfx/nvn/nvn_mtl.m": [
    [
      "static int cut_draws(void) { static int v = -1; if (v < 0) { const char *e = getenv(\"DM_NVN_CUT\"); v = e ? atoi(e) : 64; MLOG(\"segmented submission: a segment is submitted between passes every %d draws (DM_NVN_CUT, 0 = off)\", v); } return v; }",
      "static int cut_draws(void) {\n    static int v = -2; // -2 unread, -1 adaptive\n    if (v == -2) {\n        const char *e = getenv(\"DM_NVN_CUT\");\n        v = !e || !strcmp(e,\"auto\") ? -1 : atoi(e);\n        if (v < -1) v = -1;\n        if (v < 0) MLOG(\"Rogue2iOS efficiency: adaptive segment budget 128 draws at 120, 256 at 30/60; copy cuts preserved\");\n        else MLOG(\"segmented submission: fixed budget %d draws (DM_NVN_CUT)\",v);\n    }\n    return v < 0 ? (mtl_fps_target() >= 120 ? 128 : 256) : v;\n}"
    ],
    [
      "static int pass_split_draws(void) { static int v = -1; if (v < 0) { const char *e = getenv(\"DM_NVN_PASS_SPLIT\"); v = e ? atoi(e) : 256; } return v; }",
      "static int pass_split_draws(void) { static int v = -1; if (v < 0) { const char *e = getenv(\"DM_NVN_PASS_SPLIT\"); v = e ? atoi(e) : 512; if (v < 0) v = 512; MLOG(\"Rogue2iOS efficiency: long pass split after %d draws\",v); } return v; }"
    ],
    [
      "static int pass_split_max(void) { static int v = -1; if (v < 0) { const char *e = getenv(\"DM_NVN_PASS_SPLIT_MAX\"); v = e ? atoi(e) : 2; } return v; }",
      "static int pass_split_max(void) { static int v = -1; if (v < 0) { const char *e = getenv(\"DM_NVN_PASS_SPLIT_MAX\"); v = e ? atoi(e) : (pass_split_draws() == 256 ? 2 : 1); if (v < 0) v = 1; } return v; }"
    ]
  ],
  "dm/host/hle_thread.c": [
    [
      "if (!f || atoi(f) != 120 || (a && !strcmp(a,\"0\"))) return;",
      "if (!f || atoi(f) != 120 || !a || strcmp(a,\"1\")) return;"
    ]
  ]
}
def apply(engine):
    for name,edits in EDITS.items():
        p=Path(engine)/name
        s=p.read_text()
        for old,new in edits:
            if s.count(old)!=1: raise RuntimeError("Efficiency anchor mismatch: "+name+" "+old[:80])
            s=s.replace(old,new,1)
        p.write_text(s)
    print("Rogue2iOS efficiency: adaptive batches, reduced pass splits, diagnostic sampling opt-in",flush=True)
