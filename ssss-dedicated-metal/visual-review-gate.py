"""Fail closed. A live frame, successful draw or nonblack HUD is not fidelity.
Automated runs cannot approve themselves. The review must be independent and
bound to exact source, native archive, run and uploaded capture digest."""
import json,os,hashlib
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
def main():
    capture=O/"private-visual-evidence.json"
    proof=json.loads(capture.read_text()) if capture.is_file() else {}
    pre=O/"device-test-gate.json"
    gate=json.loads(pre.read_text()) if pre.is_file() else {}
    evidence={"run_id":os.environ.get("GITHUB_RUN_ID"),"commit":os.environ.get("GITHUB_SHA"),"archive_sha256":gate.get("ios_archive_sha256"),"capture_sha256":proof.get("sha256")}
    path=O/"independent-visual-review.json"
    approval=json.loads(path.read_text()) if path.is_file() else {}
    f=failures(evidence,approval)
    if gate.get("private_test_allowed") is not True:f.append("runtime gate failed")
    result={**evidence,"visual_fidelity_approved":not f,"reasons":f}
    O.mkdir(exist_ok=True)
    (O/"visual-review-gate.json").write_text(json.dumps(result,indent=2))
    print("SSSS_VISUAL_REVIEW_GATE",json.dumps(result),flush=True)
    if f:raise SystemExit("IPA BLOCKED: "+"; ".join(f))
if __name__=="__main__":main()
