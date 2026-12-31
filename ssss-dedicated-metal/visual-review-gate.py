"""Separate private hardware testing from visual release approval.
Real Metal and private capture proof remain mandatory for experimental IPA.
Independent visual approval remains bound to the exact run and digests."""
import json,os,re,sys
from pathlib import Path
O=Path("build-ssss-host")
PHASES=("title_sky","menu_models_and_background","character_selection","battle_arena_and_fighters","materials_lighting","correct_portraits")
def failures(evidence,approval):
    f=[]
    if not evidence.get("capture_sha256"):f.append("private GPU capture evidence missing")
    if not approval:f.append("independent visual review absent");return f
    for k in ("run_id","commit","archive_sha256","capture_sha256"):
        if not evidence.get(k) or approval.get(k)!=evidence.get(k):f.append(k+" mismatch")
    for k in PHASES:
        if approval.get("phases",{}).get(k) is not True:f.append(k+" not visually verified")
    if approval.get("approved") is not True:f.append("explicit approval absent")
    return f
def experimental_failures(evidence, gate, proof):
    f=[]
    if gate.get("private_test_allowed") is not True or gate.get("actual_gpu_validation") is not True:
        f.append("real Metal runtime gate failed")
    for k in ("archive_sha256","capture_sha256"):
        if not re.fullmatch(r"[0-9a-f]{64}",str(evidence.get(k,""))):f.append(k+" missing or malformed")
    if not re.fullmatch(r"[0-9]+",str(evidence.get("run_id",""))):f.append("run identity missing")
    if not re.fullmatch(r"[0-9a-f]{40}",str(evidence.get("commit",""))):f.append("commit identity missing")
    if not isinstance(proof.get("frames"),int) or proof["frames"]<=0 or not proof.get("drive_id"):
        f.append("private GPU capture proof missing")
    return f
def self_test():
    e={"run_id":"42","commit":"a"*40,"archive_sha256":"b"*64,"capture_sha256":"c"*64}
    gate={"private_test_allowed":True,"actual_gpu_validation":True}
    proof={"frames":73,"drive_id":"private"}
    assert not experimental_failures(e,gate,proof)
    assert failures(e,{})
    assert experimental_failures(e,{**gate,"actual_gpu_validation":False},proof)
    assert experimental_failures(e,gate,{**proof,"frames":0})
    assert experimental_failures({**e,"capture_sha256":None},gate,proof)
    approval={**e,"approved":True,"phases":{k:True for k in PHASES}}
    assert not failures(e,approval)
    assert failures(e,{**approval,"commit":"d"*40})
    print("SSSS_PRIVATE_EXPERIMENTAL_AND_VISUAL_RELEASE_GATES_OK")
def main():
    capture=O/"private-visual-evidence.json"
    proof=json.loads(capture.read_text()) if capture.is_file() else {}
    pre=O/"device-test-gate.json"
    gate=json.loads(pre.read_text()) if pre.is_file() else {}
    evidence={"run_id":os.environ.get("GITHUB_RUN_ID"),"commit":os.environ.get("GITHUB_SHA"),"archive_sha256":gate.get("ios_archive_sha256"),"capture_sha256":proof.get("sha256")}
    path=O/"independent-visual-review.json"
    approval=json.loads(path.read_text()) if path.is_file() else {}
    f=failures(evidence,approval)
    technical=experimental_failures(evidence,gate,proof)
    result={**evidence,"private_experimental_allowed":not technical,
            "visual_fidelity_approved":not f and not technical,
            "release_allowed":not f and not technical,
            "technical_reasons":technical,"reasons":f}
    O.mkdir(exist_ok=True)
    (O/"visual-review-gate.json").write_text(json.dumps(result,indent=2))
    print("SSSS_VISUAL_REVIEW_GATE",json.dumps(result),flush=True)
    if technical:raise SystemExit("PRIVATE IPA BLOCKED: "+"; ".join(technical))
    if f:print("::warning::EXPERIMENTAL PRIVATE IPA ONLY; visual release not approved: "+"; ".join(f))
if __name__=="__main__":
    if "--self-test" in sys.argv:self_test()
    else:main()
