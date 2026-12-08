"""Restore validated Linux handoff and use pinned native iOS builder."""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, tarfile, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/"config.json").read_text())
def validate():
    h=json.loads((ROOT/"handoff.json").read_text())
    for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id"):
        if h.get(k)!=C[k]: raise RuntimeError("Handoff mismatch: "+k)
    if h.get("linux_stage") not in ("build_shaders","build_mac_host","build_vk_shaders","build_gl_shaders"): raise RuntimeError("Unverified Linux stage")
    for k in ("work","romfs"):
        item=h[k]
        if not item.get("id") or int(item["size"])<=0 or not re.fullmatch(r"[a-f0-9]{64}",item["sha256"]): raise RuntimeError("Invalid Drive asset "+k)
    return h
def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument("--validate-only",action="store_true");a=p.parse_args()
    h=validate()
    if a.validate_only: return
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from drive_chunks import download_drive_file
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    temp=Path(os.environ["RUNNER_TEMP"]);work=temp/"sblade-work";out=temp/"sblade-output";engine=temp/"sblade-engine"
    work.mkdir();out.mkdir()
    if shutil.disk_usage(temp).free < int(h["romfs"]["size"])+int(h["work"]["size"])*2+30*2**30: raise RuntimeError("Insufficient Mac disk")
    for key,dest in (("work",temp/"sblade-work.tar"),("romfs",temp/"RomFS.img")):
        item=h[key]
        meta=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents",supportsAllDrives=True).execute()
        if C["drive_folder_id"] not in meta.get("parents",[]): raise RuntimeError("Asset outside project folder")
        download_drive_file(api,{**meta,**item},dest,credentials=cred)
        if digest(dest)!=item["sha256"]: raise RuntimeError("SHA-256 mismatch")
    with tarfile.open(temp/"sblade-work.tar") as t: t.extractall(work,filter="data")
    (temp/"sblade-work.tar").unlink()
    (temp/"RomFS.img").rename(work/"extract/v0/RomFS.img")
    subprocess.run(["git","init",str(engine)],check=True)
    subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
    subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
    assert subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==C["engine_pin"]
    from engine_patch import apply
    apply(engine)
    icon=work/"extract/v0/icon.jpg"
    if not icon.is_file(): raise RuntimeError("NUP lacks original game icon; supply verified original icon before building")
    ipa=out/"SBlade2iOS.ipa"
    subprocess.run([sys.executable,str(engine/"scripts/build_ipa_from_nsp.py"),str(work),"--title-id",C["title_id"],"--package","v0","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","Stellar Blade","--icon",str(icon),"--out",str(ipa),"--progress","lines"],check=True)
    with zipfile.ZipFile(ipa) as z:
        if z.testzip() is not None: raise RuntimeError("IPA CRC failure")
        names=z.namelist()
        if not any(n.startswith("Payload/") and n.endswith("/Info.plist") for n in names): raise RuntimeError("Invalid IPA")
        if any(n.lower().endswith("/romfs.img") for n in names): raise RuntimeError("Bundled RomFS is not thin")
    (out/"build-report.json").write_text(json.dumps({**{k:C[k] for k in ("project","title_id","package_version","engine_pin","patch_id")},"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(ipa),"ipa_size":ipa.stat().st_size,"romfs_sha256":h["romfs"]["sha256"]},indent=2))
if __name__=="__main__": main()
