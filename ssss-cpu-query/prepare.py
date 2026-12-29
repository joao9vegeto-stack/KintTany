from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("CPU-query seam changed: "+a[:100])
    return s.replace(a,b,1)
p=ROOT/"ssss-host/aot_bridge.c";s=p.read_text()
s=rep(s,'#include "native_registry.inc"','#include "native_registry.inc"\n#ifdef SSSS_PORT_SCHED_POLL\n#include "ssss_cpu_candidates.inc"\n#endif')
a='    if(ssss_aot_has(a)){registry[lookup(a)].fn(c);return;}'
s=rep(s,a,'''#ifdef SSSS_PORT_SCHED_POLL
    // Exact original function entries, lifted from the unchanged verified PE.
    // Keep the original archive and registry; only these three bodies differ.
    switch(a){
    case 0x004fc960u: SSSS_cpu_004FC960(c);return;
    case 0x009cdc90u: SSSS_cpu_009CDC90(c);return;
    case 0x009e9ac0u: SSSS_cpu_009E9AC0(c);return;
    default:break;
    }
#endif
'''+a)
p.write_text(s)
# Future incremental recovery may encounter the same instruction kinds.
# This is only a compile-time lifter extension; it cannot turn an unknown
# runtime instruction into a manufactured success.
p=ROOT/"ssss-host/native_recovery.py";s=p.read_text()
a='        self.lib=I.R/"libssss_aot.a";'
s=rep(s,a,'''        original_translate=self.lf.translate
        def cpu_translate(i,labels):
            if i.mnemonic=="cpuid":return ["ssss_cpuid(c);"]
            if i.mnemonic=="rdtsc":return ["ssss_rdtsc(c);"]
            if i.mnemonic in ("pusha","pushal","pushad"):return ["ssss_pushad(c);"]
            if i.mnemonic in ("popa","popal","popad"):return ["ssss_popad(c);"]
            return original_translate(i,labels)
        self.lf.translate=cpu_translate
'''+a)
a=r'#include "cpu.h"\n#include <stdio.h>'
s=rep(s,a,r'#include "cpu.h"\n#include "ssss_cpu_query.h"\n#include <stdio.h>')
p.write_text(s);compile(s,str(p),"exec")
# Keep the original pending destination: no previous first-frame IPA exists.
# Preserve its real-frame gate, and explicitly reject a CPU trap in the Metal probe.
p=ROOT/"ssss-first-frame/probe.py";s=p.read_text()
s=rep(s,'bad=re.compile(r"IMPORT_NOT_READY','bad=re.compile(r"AOT_UNSUPPORTED_INSTRUCTION|AOT_INVALID_FALLTHROUGH|IMPORT_NOT_READY')
p.write_text(s);compile(s,str(p),"exec")
print("SSSS_CPU_QUERY_OVERLAY_APPLIED",flush=True)
