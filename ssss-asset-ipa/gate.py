"""Private diagnostic IPA gate, deliberately NOT the gameplay release gate."""
import json,re
from pathlib import Path
def failures(assets,r,s):
    f=[]
    specs={"resource.cpk":3952789648,"localize.cpk":5287539936}
    if {x.get("name"):x.get("bytes") for x in assets.get("files",[]) if x.get("verified") is True}!=specs:f.append("real CPK verification missing")
    if not r.get("crt_reached") or not r.get("unavailable_returns"):f.append("original startup not verified")
    if r.get("init_returned_success") is not False or r.get("authorized_platform_provider") is not False or r.get("gameplay_verified") is not False:f.append("unexpected platform/gameplay claim")
    if r.get("status")!="timeout_after_init_failure" or r.get("timed_out") is not True or r.get("exit_code") is not None:f.append("60-second no-crash diagnostic window not verified")
    if r.get("next_blocked_import") or r.get("unresolved_native_target_observed"):f.append("known runtime blocker")
    if "SSSS_LOCAL_UTILS_READY:" not in s:f.append("local utilities not reached")
    if re.search(r"IMPORT_NOT_READY|IMPORT_DISPATCH_FAILED|GUEST_MEMORY_FAULT|UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY|RETURN_ABI_NOT_READY|SSSS_BRIDGE_FAULT|SSSS_LOCAL_SHUTDOWN:",s):f.append("fatal marker or guest shutdown observed")
    if not re.search(r"SSSS_CPK_READ (?:resource|localize)\.cpk bytes=[1-9][0-9]*",s):f.append("no confirmed positive read of actual CPK")
    return f
def main():
    p=Path("build-ssss-host")
    a=json.loads((p/"real-assets.json").read_text())
    r=json.loads((p/"init-unavailable.json").read_text())
    s=(p/"real-startup-init-unavailable.log").read_text(errors="replace")
    f=failures(a,r,s)
    report={"private_test_allowed":not f,"reasons":f,"gameplay_verified":False,"authorized_platform_provider":False,"full_graphics_suite_verified":False,"status":r.get("status"),"read_samples":len(re.findall(r"SSSS_CPK_READ ",s))}
    (p/"device-test-gate.json").write_text(json.dumps(report,indent=2))
    print("SSSS_ASSET_IPA_GATE",json.dumps(report),flush=True)
    if f:raise SystemExit("Experimental IPA blocked: "+"; ".join(f))
if __name__=="__main__":main()
