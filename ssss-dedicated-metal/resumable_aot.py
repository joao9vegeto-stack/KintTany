"""Install resumable AOT compilation after all recovery overlays."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def apply(root):
    host=root/"ssss-host"
    shutil.copyfile(H/"aot_batch.py",host/"aot_batch.py")
    p=host/"native_recovery.py";s=p.read_text()
    anchor="import integrate as I"
    if s.count(anchor)!=1:raise RuntimeError("Private checkpoint import seam changed")
    s=s.replace(anchor,anchor+"\nimport aot_batch")
    start=s.index("        objects=[];accepted=set()")
    end=s.index('        self.rounds.append({"required":',start)
    s=s[:start]+'''        print(f"SSSS_AOT_DISCOVERY_COMPLETE candidates={len(seen)} lifted={len(pending)} rejected={len(self.rejected)}",flush=True)
        from aot_batch import compile_pending
        objects,accepted=compile_pending(self,pending,mandatory,start)
'''+s[end:]
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"smoke.py";s=p.read_text()
    a='    if not (O/"aot-discovery.json").exists():'
    if s.count(a)!=1:raise RuntimeError("Completed checkpoint seam changed")
    s=s.replace(a,'''    from completed_checkpoint import restore
    restored=restore(recovery)
    if not restored and not (O/"aot-discovery.json").exists():''')
    shutil.copyfile(H/"completed_checkpoint.py",host/"completed_checkpoint.py")
    anchor="    for attempt in range(1,MAX_ROUNDS+1):"
    if s.count(anchor)!=1:raise RuntimeError("Startup budget seam changed")
    # The previous 50-minute startup budget also included the initial
    # discovery and compilation; even a successful large build was blocked.
    s=s.replace(anchor,"    start=time.monotonic() # separate runtime validation budget\n"+anchor)
    # Keep the first pass byte-for-byte equivalent so the Build31
    # checkpoint is reusable. Run APK-directed discovery only AFTER it.
    a="    start=time.monotonic() # separate runtime validation budget"
    if s.count(a)!=1:raise RuntimeError("APK audit phase seam changed")
    s=s.replace(a,'''    from apk_symbol_audit import expand
    expand(recovery)
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
    shutil.copyfile(H/"apk_symbol_audit.py",host/"apk_symbol_audit.py")
    print("SSSS_RESUMABLE_AOT_OVERLAY_READY",flush=True)
