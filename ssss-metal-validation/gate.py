"""Final gate: original assets and actual live Metal readbacks on same archive.
A null-host diagnostic never grants permission to publish."""
import hashlib,json,re,os
from pathlib import Path
P=Path("build-ssss-host")
def failures(pre,assets,real,log,sha):
    f=[]
    if pre.get("actual_gpu_test_allowed") is not True or pre.get("ios_archive_sha256")!=sha:f.append("null preflight/identity mismatch")
    if pre.get("diagnostic_only") or pre.get("known_external_boundary"):f.append("external user provider unavailable; diagnostic only, no IPA")
    if real.get("ios_archive_sha256")!=sha:f.append("Metal archive mismatch")
    if real.get("real_metal") is not True or real.get("changing_nonblack_d3d9_frames_verified") is not True or real.get("stopped_by_probe") is not True or real.get("alive_after_frame_hold") is not True:f.append("live changing Metal frames not verified")
    if real.get("authorized_platform_provider") is not False or real.get("gameplay_verified") is not False or real.get("menu_verified") is not False:f.append("unverified platform/gameplay claim")
    if real.get("fatal") or re.search(r"IMPORT_NOT_READY|IMPORT_DISPATCH_FAILED|GUEST_MEMORY_FAULT|UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY|SSSS_BRIDGE_FAULT|AOT_UNSUPPORTED_INSTRUCTION|AOT_INVALID_FALLTHROUGH|RETURN_ABI_NOT_READY|MSVC C\+\+ EH:|not translated:|shader failed to compile:|SSSS_LOCAL_SHUTDOWN:|smoke: no GPU device|smoke: no renderer",log):f.append("real GPU runtime failure")
    if "GPU backend: metal" not in log or "SSSS_DEVICE_INIT_UNAVAILABLE: false, original caller resumes" not in log:f.append("real GPU provider-unavailable path unverified")
    if {x.get("name"):x.get("bytes") for x in assets.get("files",[]) if x.get("verified") is True}!={"resource.cpk":3952789648,"localize.cpk":5287539936}:f.append("asset identities missing")
    if not all(re.search(r"SSSS_CPK_READ "+n+r"\.cpk bytes=[1-9]\d*",log) for n in ("resource","localize")):f.append("actual GPU did not read both original assets")
    frames=real.get("distinct_frames",[])
    if len(frames)<3 or len({x.get("hash") for x in frames})!=len(frames) or len({x.get("frame") for x in frames})!=len(frames):f.append("distinct frame evidence missing")
    return f
def main():
    lib=Path(os.environ["RUNNER_TEMP"])/"ssss-host/libssss_aot.a"
    with lib.open("rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
    pre,assets,real=[json.loads((P/n).read_text()) for n in ("null-host-preflight.json","real-assets.json","first-frame.json")]
    log=(P/"first-frame-metal.log").read_text(errors="replace")
    f=failures(pre,assets,real,log,sha)
    result={"private_test_allowed":not f,"reasons":f,"ios_archive_sha256":sha,
            "gameplay_verified":False,"authorized_platform_provider":False,
            "full_graphics_suite_verified":False,"null_host_status":pre.get("null_host_status"),
            "actual_gpu_validation":not f}
    (P/"device-test-gate.json").write_text(json.dumps(result,indent=2))
    print("SSSS_REAL_METAL_PUBLICATION_GATE",json.dumps(result),flush=True)
    if f:raise SystemExit("; ".join(f))
if __name__=="__main__":main()
