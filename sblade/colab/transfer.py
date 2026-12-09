"""Fetch the exact successful handoff run, verify its IPA, upload to project Drive."""
from pathlib import Path
import hashlib, json, re, shutil, time, zipfile
import requests
from archive_ingest import upload_checked, file_hashes
from source_archive import GAME_FOLDER_ID, list_children
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
API="https://api.github.com/repos/joao9vegeto-stack/KintTany"
def transfer(api, token, root, wait_seconds=0):
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json"}
    def get(path,params=None):
        r=requests.get(API+path,headers=headers,params=params,timeout=60);r.raise_for_status();return r.json()
    commits=get("/commits",{"sha":"SBlade2iOS","path":"sblade/handoff.json","per_page":1})
    if not commits: raise RuntimeError("No validated handoff published")
    sha=commits[0]["sha"]
    deadline=time.monotonic()+wait_seconds
    while True:
        runs=get("/actions/workflows/sblade.yml/runs",{"branch":"SBlade2iOS","head_sha":sha,"event":"push","per_page":100})["workflow_runs"]
        runs=[r for r in runs if r["head_sha"]==sha and r["head_branch"]=="SBlade2iOS"]
        if runs:
            run=max(runs,key=lambda x:x["id"])
            print("Run:",run["html_url"],run["status"],run.get("conclusion"),flush=True)
            if run["status"]=="completed":
                if run["conclusion"]!="success": raise RuntimeError("Mac workflow did not succeed: "+run["html_url"])
                break
        if time.monotonic()>=deadline: raise RuntimeError("Exact handoff run not completed; rerun this cell after Actions finishes")
        time.sleep(30)
    artifacts=get("/actions/runs/"+str(run["id"])+"/artifacts",{"per_page":100})["artifacts"]
    name="SBlade2iOS-"+str(run["run_number"])
    matches=[a for a in artifacts if a["name"]==name and not a["expired"]]
    if len(matches)!=1: raise RuntimeError("Expected one matching unexpired IPA artifact")
    art=matches[0]; archive=root/(name+".zip"); part=archive.with_suffix(".part")
    for attempt in range(3):
        try:
            with requests.get(API+"/actions/artifacts/"+str(art["id"])+"/zip",headers=headers,stream=True,timeout=(30,180)) as r:
                r.raise_for_status()
                with part.open("wb") as f:
                    for block in r.iter_content(8*1024*1024):
                        if block: f.write(block)
            if part.stat().st_size!=art["size_in_bytes"]: raise RuntimeError("Artifact size mismatch")
            if art.get("digest"):
                if "sha256:"+file_hashes(part)[1]!=art["digest"]: raise RuntimeError("Artifact hash mismatch")
            part.replace(archive);break
        except (requests.RequestException,OSError,RuntimeError):
            if attempt==2: raise
            time.sleep(3*(attempt+1))
    with zipfile.ZipFile(archive) as z:
        for filename in ("SBlade2iOS.ipa","build-report.json"):
            accepted={filename}
            if filename=="SBlade2iOS.ipa":
                accepted.add(f"{name}-{sha[:8]}.ipa")
            members=[i.filename for i in z.infolist() if not i.is_dir() and i.filename.rsplit("/",1)[-1] in accepted]
            if len(members)!=1: raise RuntimeError(f"Missing or duplicate artifact: expected {sorted(accepted)}, got {members}")
            with z.open(members[0]) as f,(root/filename).open("wb") as out: shutil.copyfileobj(f,out,8*1024*1024)
    report=json.loads((root/"build-report.json").read_text())
    for k in ("project","title_id","package_version","engine_pin","patch_id"):
        if report[k]!=C[k]: raise RuntimeError("IPA provenance mismatch: "+k)
    if report["github_sha"]!=sha or str(report["run_id"])!=str(run["id"]): raise RuntimeError("Wrong build/run")
    ipa=root/"SBlade2iOS.ipa"
    if file_hashes(ipa)[1]!=report["ipa_sha256"] or ipa.stat().st_size!=report["ipa_size"]: raise RuntimeError("IPA integrity mismatch")
    def put(path,name):
        md5,sha256=file_hashes(path)
        found=[x for x in list_children(api,GAME_FOLDER_ID) if x["name"]==name]
        if len(found)>1: raise RuntimeError("Duplicate output "+name)
        if found:
            x=found[0]
            if int(x["size"])!=path.stat().st_size or x["md5Checksum"]!=md5: raise RuntimeError("Conflicting Drive file "+name)
            return x
        return upload_checked(api,path,name)
    a=put(ipa,name+"-"+sha[:8]+".ipa")
    b=put(root/"build-report.json",name+"-"+sha[:8]+"-report.json")
    archive.unlink()
    print("Verified Drive IPA: https://drive.google.com/file/d/"+a["id"]+"/view",flush=True)
    return a,b
