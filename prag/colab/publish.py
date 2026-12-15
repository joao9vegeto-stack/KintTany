"""Upload validated Linux outputs; dispatch only by a single handoff commit."""
import base64, json, os, tarfile
from pathlib import Path
import requests
from archive_ingest import upload_checked
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
def publish(api, work, token=None):
    work=Path(work)
    stage=json.loads((work/"linux-stage.json").read_text())
    for k in ("engine_pin","title_id","package_version","patch_id"):
        if stage[k]!=C[k]: raise RuntimeError("Linux provenance mismatch")
    # Do not transfer a second copy of the large RomFS inside the workspace.
    rom=work/"extract/v196608/RomFS.img"
    archive=work.parent/"linux-work.tar"
    with tarfile.open(archive,"w") as t:
        for name in ("extract","profile","patched_v196608","patched_v196608.key","nro_v196608","nro_v196608.key","shader","aoc","aoc.key","logs","linux-stage.json"):
            p=work/name
            if p.exists():
                t.add(p,arcname=name,filter=lambda x: None if x.name=="extract/v196608/RomFS.img" or x.issym() or x.islnk() else x)
    rom_record=upload_checked(api,rom,"romfs.img")
    work_record=upload_checked(api,archive,"linux-work.tar")
    h={**{k:C[k] for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id")},"linux_stage":stage["stage"],"romfs":rom_record,"work":work_record,"source_sha256":stage["source_sha256"],"shader_count":stage["shader_count"],"metal_shards":4,"mac_parallel_revision":"distributed-metal-v1"}
    # Upload a verified manifest even when no GitHub credential exists in Colab.
    manifest=work.parent/"prag-handoff-ready.json"
    manifest.write_text(json.dumps(h,indent=2)+"\n")
    record=upload_checked(api,manifest,"prag-handoff-ready.json")
    print("HANDOFF DRIVE VERIFIED:",record["id"],flush=True)
    print(json.dumps(h,indent=2),flush=True)
    if not token:
        print("GitHub dispatch pending: commit this verified manifest to Prag2iOS/prag/handoff.json.",flush=True)
        return h
    url="https://api.github.com/repos/joao9vegeto-stack/KintTany/contents/prag/handoff.json"
    headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json"}
    old=requests.get(url,headers=headers,params={"ref":"Prag2iOS"},timeout=30)
    payload={"branch":"Prag2iOS","message":"Prag2iOS verified Linux handoff","content":base64.b64encode(json.dumps(h,indent=2).encode()).decode()}
    if old.ok: payload["sha"]=old.json()["sha"]
    elif old.status_code!=404: old.raise_for_status()
    resp=requests.put(url,headers=headers,json=payload,timeout=60);resp.raise_for_status()
    print("Handoff commit:",resp.json()["commit"]["sha"],flush=True)
    return h
