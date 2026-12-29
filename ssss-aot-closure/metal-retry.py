"""Repair a genuinely observed missing entry in the actual Metal stage.
Always revalidate the final archive through startup and the real-frame gate.
No recovery on authentication, unsupported instructions, or generic crashes.
"""
import json,re,subprocess,sys,time,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"ssss-host"))
import integrate as I
import smoke
from native_recovery import Recovery
O=I.O
def main():
    start=time.monotonic()
    ledger=[]
    for attempt in range(1,9):
        if time.monotonic()-start>3000:raise RuntimeError("Metal recovery wall-time budget exhausted")
        result=O/"first-frame.json";log=O/"first-frame-metal.log"
        result.unlink(missing_ok=True);log.unlink(missing_ok=True)
        print(f"SSSS_METAL_RECOVERY_ROUND {attempt}/8",flush=True)
        proc=subprocess.run([sys.executable,"-u",str(ROOT/"ssss-first-frame/probe.py")])
        if not proc.returncode:
            print("SSSS_METAL_CLOSURE_VERIFIED",flush=True)
            return
        if not result.is_file() or not log.is_file():raise SystemExit("Metal build/probe failed; no observed target to repair")
        data=json.loads(result.read_text())
        fatal=data.get("fatal") or ""
        m=re.search(r"(?:UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY) ([0-9a-fA-F]{8})",fatal)
        if not m:raise SystemExit("Metal probe failed for a non-recoverable reason: "+fatal)
        target=int(m.group(1),16)
        if target in ledger or attempt==8:raise RuntimeError("Repeated target or Metal recovery budget exhausted")
        shutil.copyfile(log,O/f"first-frame-metal-retry-{attempt:02d}.log")
        shutil.copyfile(result,O/f"first-frame-retry-{attempt:02d}.json")
        recovery=Recovery()
        if target in recovery.known or not recovery.code(target):raise RuntimeError("Cannot safely recover Metal target")
        ledger.append(target)
        (O/"metal-recovery-ledger.json").write_text(json.dumps({"observed":[f"{a:08x}" for a in ledger],"gameplay_verified":False},indent=2))
        recovery.recover(target)
        # New archive digest: repeat the actual startup, provider-unavailable
        # result, CPK reads, and existing diagnostic gate before GPU probe.
        smoke.main()
        for script in ("ssss-init-unavailable/verify.py","ssss-real-assets/verify.py","ssss-asset-ipa/gate.py"):
            subprocess.run([sys.executable,"-u",str(ROOT/script)],check=True)
    raise RuntimeError("Metal recovery exhausted")
if __name__=="__main__":main()
