"""Null graphics is useful for CPU/CRT tests, not SM3 game rendering.
Never grant publication on this step. Only the documented reproducible
null renderer failure qualifies for proceeding to the actual GPU probe."""
import json,re
from pathlib import Path
P=Path("build-ssss-host")
# This is an isolated graphics observation of an already observed original
# failure path. Do not simulate SteamUser, return an identity or authorize a release.
USER_BOUNDARY="steam_api.dll!SteamUser"
def known_user_boundary(r,log):
    if not (r.get("crt_reached") is True and r.get("unavailable_returns",0)>0
            and r.get("init_returned_success") is False
            and r.get("authorized_platform_provider") is False
            and r.get("gameplay_verified") is False):return False
    if (r.get("status")!="next_unimplemented_dependency" or r.get("exit_code")!=42
        or r.get("next_blocked_import")!=USER_BOUNDARY or r.get("unresolved_native_target_observed")
        or r.get("timed_out")):return False
    required=("SSSS_LOCAL_UTILS_READY:","SSSS_LOCAL_STORAGE_READY:","ssss.localstorage!FileRead",
              "ssss.localstorage!GetFileCount","ssss.localstorage!GetQuota","d3d9: present back buffer")
    if not all(marker in log for marker in required):return False
    if not all(re.search(r"SSSS_CPK_READ "+n+r"\.cpk bytes=[1-9]\d*",log) for n in ("resource","localize")):return False
    if re.search(r"IMPORT_DISPATCH_FAILED|SSSS_BRIDGE_FAULT|SSSS_LOCAL_SHUTDOWN:|AOT_UNSUPPORTED_INSTRUCTION|AOT_INVALID_FALLTHROUGH|RETURN_ABI_NOT_READY|UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY|GUEST_MEMORY_FAULT",log):return False
    return re.findall(r"^IMPORT_NOT_READY ([^\r\n]+)",log,re.M)==[USER_BOUNDARY] and re.findall(r"^SSSS_POST_CRT_IMPORT_BOUNDARY: ([^\r\n]+)",log,re.M)==[USER_BOUNDARY]
def classify(r,log):
    if known_user_boundary(r,log):return True,"observed storage success and unavailable user boundary; GPU diagnosis only"
    if not (r.get("crt_reached") and r.get("unavailable_returns",0)>0
            and r.get("init_returned_success") is False
            and r.get("authorized_platform_provider") is False
            and r.get("gameplay_verified") is False):
        return False,"original startup/failure path not verified"
    if r.get("next_blocked_import") or r.get("unresolved_native_target_observed"):
        return False,"known external or missing native target"
    if "SSSS_LOCAL_UTILS_READY:" not in log:
        return False,"local utilities not reached"
    if not all(re.search(r"SSSS_CPK_READ "+n+r"\.cpk bytes=[1-9]\d*",log) for n in ("resource","localize")):
        return False,"both original assets must be read"
    if re.search(r"IMPORT_NOT_READY|IMPORT_DISPATCH_FAILED|SSSS_BRIDGE_FAULT|SSSS_LOCAL_SHUTDOWN:|AOT_UNSUPPORTED_INSTRUCTION|AOT_INVALID_FALLTHROUGH|RETURN_ABI_NOT_READY|UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY",log):
        return False,"non-renderer fatal boundary"
    if r.get("status")=="timeout_after_init_failure" and r.get("timed_out") is True and r.get("exit_code") is None and "GUEST_MEMORY_FAULT" not in log:
        return True,"null diagnostic timeout; GPU still unverified"
    if (r.get("status")=="signal_after_init_failure" and r.get("exit_code")==-6
        and "shader model 3 runs on the GPU renderer only" in log
        and len(re.findall(r"d3d9: draw \d+:",log))>=8
        and re.findall(r"GUEST_MEMORY_FAULT ([0-9a-fA-F]{8}) (\d+)",log)==[("00000000","4")]):
        return True,"known null-host SM3 draw then null read; causality unproved; real GPU must be tested"
    return False,"unexpected null-host outcome"
def main():
    r=json.loads((P/"init-unavailable.json").read_text())
    log=(P/"real-startup-init-unavailable.log").read_text(errors="replace")
    ok,why=classify(r,log)
    (P/"device-test-gate.json").unlink(missing_ok=True)
    external=known_user_boundary(r,log)
    report={"actual_gpu_test_allowed":ok,"reason":why,"diagnostic_only":external,
            "known_external_boundary":USER_BOUNDARY if external else None,"null_host_status":r["status"],
            "null_host_exit_code":r.get("exit_code"),"ios_archive_sha256":r["ios_archive_sha256"],
            "private_test_allowed":False,"gameplay_verified":False,"authorized_platform_provider":False}
    (P/"null-host-preflight.json").write_text(json.dumps(report,indent=2))
    print("SSSS_NULL_HOST_PREFLIGHT",json.dumps(report),flush=True)
    if not ok:raise SystemExit(why)
if __name__=="__main__":main()
