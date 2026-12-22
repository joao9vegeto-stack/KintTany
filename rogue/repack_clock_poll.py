"""Targeted bounded clock-poll backoff for the observed Rogue TaskThread1."""
from pathlib import Path
EDITS={
  "dm/host/hle_os.c": [
    [
      "__thread uint64_t dm_clock_reads;\nvoid guest_clock_read_wait(void) {",
      "__thread uint64_t dm_clock_reads;\n\n#include \"rogue_clock_poll.h\"\n#include <time.h>\n// No clock virtualization, no guest memory write. Restrict to the observed\n// worker and native 120 selection. The original guest counter is read AFTER\n// this bounded sleep, so elapsed-time simulation and all deadlines stay real.\nvoid rogue_clock_poll(uint64_t site, uint64_t frame) {\n    static __thread int enabled = -1;\n    static __thread rogue_poll_state st;\n    static __thread unsigned long long sleeps, slept_ns;\n    if (enabled < 0) {\n        const char *f = getenv(\"DM_FPS_TARGET\"), *e = getenv(\"DM_ROGUE_CLOCK_POLL\");\n        char name[64] = {0};\n        enabled = f && !strcmp(f,\"120\") && (!e || strcmp(e,\"0\")) &&\n            !pthread_getname_np(pthread_self(),name,sizeof name) &&\n            strstr(name,\"[TaskThread1]Gear::Thread\") != NULL;\n    }\n    if (!enabled) return;\n    uint64_t now = now_ns();\n    if (!rogue_poll_step(&st,site,frame,now)) return;\n    if (guest_clock_pinned() || dm_detclock_enabled()) { st.count=0; return; }\n    struct timespec ts = {0,60000};\n    nanosleep(&ts,NULL);\n    uint64_t after = now_ns();\n    rogue_poll_resume(&st,after);\n    slept_ns += after >= now ? after-now : 0;\n    if (++sleeps == 1 || !(sleeps % 4096))\n        LOG(\"Rogue2iOS clock poll: TaskThread1 repeated clock reads, sleeps %llu, actual slept %.2f ms (clock unchanged)\",sleeps,(double)slept_ns/1e6);\n}\n\nvoid guest_clock_read_wait(void) {"
    ]
  ],
  "dm/host/hle.c": [
    [
      "                guest_clock_read_wait();\n                uint64_t t = guest_ticks();",
      "                guest_clock_read_wait();\n                extern void rogue_clock_poll(uint64_t,uint64_t);\n                rogue_clock_poll(ret_addr,regs[29]);\n                uint64_t t = guest_ticks();"
    ]
  ],
  "dm/host/hle_svc.c": [
    [
      "case 0x1E: { guest_clock_read_wait(); regs[0] = guest_ticks(); return 0; }",
      "case 0x1E: { guest_clock_read_wait(); extern void rogue_clock_poll(uint64_t,uint64_t); rogue_clock_poll(orig_addr,regs[29]); regs[0] = guest_ticks(); return 0; }"
    ]
  ]
}
def apply(engine):
    engine=Path(engine)
    for name,edits in EDITS.items():
        p=engine/name
        s=p.read_text()
        for old,new in edits:
            if s.count(old)!=1: raise RuntimeError("clock-poll anchor mismatch: "+name)
            s=s.replace(old,new,1)
        p.write_text(s)
    (engine/"dm/host/rogue_clock_poll.h").write_bytes(Path(__file__).with_name("rogue_clock_poll.h").read_bytes())
    print("Rogue2iOS clock poll: exact host anchors verified; original counter preserved",flush=True)
