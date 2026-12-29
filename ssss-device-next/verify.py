"""Fail closed: a successful diagnostic run is not a working game."""
import json
from pathlib import Path
def reasons(r,a):
    failures=[]
    if not r.get("crt_reached"):failures.append("CRT not completed")
    if not r.get("authorized_platform_provider"):failures.append("authorized platform provider unavailable")
    if r.get("next_blocked_import"):failures.append("blocked import: "+r["next_blocked_import"])
    if r.get("unresolved_native_target_observed"):failures.append("unresolved native target")
    if r.get("timed_out"):failures.append("execution timeout")
    if r.get("exit_code")!=0:failures.append("nonzero or missing exit code")
    if not r.get("gameplay_verified"):failures.append("gameplay not verified")
    if not any(x.get("seed")=="0043c4e0" and x.get("compiled",0)>0 for x in a.get("rounds",[])):failures.append("known target recovery not verified")
    return failures
def main():
    p=Path("build-ssss-host")
    r=json.loads((p/"init-unavailable.json").read_text())
    a=json.loads((p/"native-recovery.json").read_text())
    fail=reasons(r,a)
    report={"ipa_ready":not fail,"reasons":fail,"native_entries":a.get("native_entries"),"last_status":r.get("status")}
    (p/"device-release-gate.json").write_text(json.dumps(report,indent=2))
    print("SSSS_DEVICE_RELEASE_GATE",json.dumps(report),flush=True)
    if fail:raise SystemExit("IPA blocked: "+"; ".join(fail))
if __name__=="__main__":main()
