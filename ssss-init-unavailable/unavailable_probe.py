import json,os,re,subprocess
from pathlib import Path
def run_probe(binary,exe,kit,out,baseline):
    log=out/"real-startup-init-unavailable.log"
    env=dict(os.environ,SSSS_PROBE_BEYOND_CRT="1",SSSS_PROBE_INIT_UNAVAILABLE="1")
    result={"native_arm64":True,"source_unchanged":True,"init_returned_success":False,
            "authorized_platform_provider":False,"gameplay_verified":False,
            "ios_archive_sha256":baseline["ios_archive_sha256"],"exit_code":None,"timed_out":False}
    try:
        with log.open("w") as f:
            q=subprocess.run([str(binary),str(exe)],cwd=kit,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=60)
        result["exit_code"]=q.returncode
    except subprocess.TimeoutExpired:result["timed_out"]=True
    s=log.read_text(errors="replace")
    marker="SSSS_INIT_UNAVAILABLE_RETURN: false, original caller resumes"
    result["unavailable_returns"]=s.count(marker)
    result["crt_reached"]="SSSS_REAL_STARTUP_COMPLETE:" in s
    tail=s.split(marker,1)[1] if marker in s else ""
    boundary=re.search(r"^(?:SSSS_POST_CRT_IMPORT_BOUNDARY: |IMPORT_NOT_READY )([^\r\n]+)",tail,re.M)
    missing=re.search(r"(?:UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY) ([0-9a-fA-F]{8})",tail)
    result["next_blocked_import"]=boundary.group(1) if boundary else None
    result["unresolved_native_target_observed"]=bool(missing)
    result["subsequent_import_calls"]=sum("[guest-import]" in l for l in tail.splitlines())
    if not result["crt_reached"] or not result["unavailable_returns"]:
        result["status"]="probe_did_not_observe_failure_return"
    elif result["timed_out"]:result["status"]="timeout_after_init_failure"
    elif boundary:result["status"]="next_unimplemented_dependency"
    elif missing:result["status"]="unresolved_native_target"
    elif result["exit_code"]==0:result["status"]="process_exited_zero"
    elif result["exit_code"] is not None and result["exit_code"]<0:result["status"]="signal_after_init_failure"
    else:result["status"]="process_exited_nonzero"
    (out/"init-unavailable.json").write_text(json.dumps(result,indent=2))
    print(tail[-14000:],flush=True)
    print("SSSS_INIT_UNAVAILABLE_RESULT",json.dumps(result),flush=True)
    if result["status"]=="probe_did_not_observe_failure_return":
        raise RuntimeError("No observed unavailable return")
