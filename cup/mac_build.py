"""Verified handoff + bounded Mac compilation + resumable native cache."""
import hashlib,json,os,plistlib,re,shutil,signal,sqlite3,subprocess,sys,tarfile,time,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
C=json.loads((ROOT/"config.json").read_text())
def digest(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def validate():
    h=json.loads((ROOT/"handoff.json").read_text())
    for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id"):
        if h.get(k)!=C[k]:raise RuntimeError("Handoff mismatch: "+k)
    if h.get("linux_stage")!="build_shaders" or int(h.get("shader_count",0))<3000 or h.get("metal_shards")!=4:raise RuntimeError("Incomplete Linux split")
    for field in ("resume_run_id","reuse_shards_run_id"):
        if h.get(field) is not None and not re.fullmatch(r"[0-9]+",str(h[field])):raise RuntimeError("Invalid "+field)
    if not re.fullmatch(r"[a-f0-9]{64}",h.get("source_sha256","")):raise RuntimeError("Invalid source hash")
    for k in ("work","romfs","aoc"):
        item=h[k]
        if not item.get("id") or int(item["size"])<=0 or not re.fullmatch(r"[a-f0-9]{64}",item["sha256"]):raise RuntimeError("Invalid Drive asset "+k)
    return h
def identity(h):
    return {k:h[k] for k in ("title_id","engine_pin","patch_id","source_sha256","work","romfs","aoc")}
def restore_cache(work,checkpoint,h):
    if not (checkpoint/"identity.json").is_file():return
    if json.loads((checkpoint/"identity.json").read_text())!=identity(h):raise RuntimeError("Wrong checkpoint identity")
    dst=work/"shader/cache";dst.mkdir(parents=True,exist_ok=True)
    for p in checkpoint.glob("*.db"):
        with sqlite3.connect("file:"+str(p)+"?mode=ro",uri=True) as db:
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise RuntimeError("Corrupt shader checkpoint "+p.name)
        shutil.copy2(p,dst/p.name)
    print("Restored verified Metal cache",flush=True)
def save_cache(work,checkpoint,h):
    checkpoint.mkdir(parents=True,exist_ok=True)
    cache=work/"shader/cache"
    for p in cache.glob("*.db"):
        dest=checkpoint/p.name
        if dest.exists():dest.unlink()
        try:
            with sqlite3.connect("file:"+str(p)+"?mode=ro",uri=True,timeout=10) as src,sqlite3.connect(dest) as dst:
                src.backup(dst,pages=1024,sleep=.05)
                if dst.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise RuntimeError("Invalid cache")
            print("Checkpoint:",dest.name,dest.stat().st_size,flush=True)
        except Exception as e:
            dest.unlink(missing_ok=True); print("Cannot preserve",p.name,type(e).__name__,flush=True)
    (checkpoint/"identity.json").write_text(json.dumps(identity(h),indent=2))
GIB=2**30
def disk_budget(h,shard_mode):
    # Workspace tar and its extracted copy briefly coexist. RomFS and AOC
    # are renamed on the same volume, not duplicated in a thin IPA.
    inputs=sum(int(h[k]["size"]) for k in ("romfs","aoc","work"))
    extraction=int(h["work"]["size"])
    # Reserve 12 GiB for engine/compiler/cache per shard, 20 GiB for final
    # merge, Xcode intermediates and IPA. These are conservative estimates
    # for this 3,131-key Cuphead profile, not a fixed 40 GiB large-game tax.
    reserve=(12 if shard_mode else 20)*GIB
    return inputs+extraction+reserve

def check_disk(temp,required,label):
    free=shutil.disk_usage(temp).free
    print(f"[CH2iOS] Disk {label}: {free/GIB:.2f} GiB free / {required/GIB:.2f} GiB required",flush=True)
    if free<required:
        raise RuntimeError(f"Insufficient Mac free space ({label}): {free/GIB:.2f} GiB available, {required/GIB:.2f} GiB needed")

def main():
    h=validate()
    if "--validate-only" in sys.argv:
        # Regression: all four run-2 runners reported 42 GiB available.
        # Both budgets must fit the verified Cuphead handoff.
        if disk_budget(h,True)>=42*GIB or disk_budget(h,False)>=42*GIB:
            raise RuntimeError("Cuphead disk budget regression")
        print(f"Verified handoff: shard {disk_budget(h,True)/GIB:.2f} GiB; final {disk_budget(h,False)/GIB:.2f} GiB",flush=True)
        return
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from drive_chunks import download_drive_file
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    temp=Path(os.environ["RUNNER_TEMP"]);work=temp/"cup-work";out=temp/"cup-output";engine=temp/"cup-engine"
    work.mkdir();out.mkdir()
    shard_mode=os.environ.get("CUP_SHARD_INDEX") is not None
    check_disk(temp,disk_budget(h,shard_mode),"before restoring verified handoff")
    for key,dest in (("work",temp/"cup-work.tar"),("romfs",temp/"RomFS.img"),("aoc",temp/"1.img")):
        item=h[key]
        meta=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute()
        from drive_location import verify_location
        verify_location(api,meta,item,C["drive_folder_id"],key)
        download_drive_file(api,{**meta,**item},dest,credentials=cred)
        if digest(dest)!=item["sha256"]:raise RuntimeError("SHA256 mismatch "+key)
        if key=="work":
            with tarfile.open(dest) as t:t.extractall(work,filter="data")
            dest.unlink()
    (temp/"RomFS.img").rename(work/"extract/v655360/RomFS.img")
    (work/"aoc").mkdir(exist_ok=True)
    (temp/"1.img").rename(work/"aoc/1.img")
    stage=json.loads((work/"linux-stage.json").read_text())
    for k in ("title_id","engine_pin","patch_id","source_sha256","shader_count"):
        if stage[k]!=h[k]:raise RuntimeError("Linux provenance mismatch "+k)
    subprocess.run(["git","init",str(engine)],check=True)
    subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
    subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
    if subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()!=C["engine_pin"]:raise RuntimeError("Engine mismatch")
    restore_cache(work,temp/"cup-resume",h)
    check_disk(temp,(8 if shard_mode else 12)*GIB,"after restore and engine checkout")
    merged=temp/"cup-shards"
    if not shard_mode:
        from external_aoc import apply
        apply(engine)
        from launcher_patch import apply as apply_launcher
        apply_launcher(engine)
        if not merged.is_dir():raise RuntimeError("Missing verified shards; refusing duplicate full compile")
        from mac_shards import merge_shards
        merge_shards(engine,work,merged,identity(h),h["shader_count"],int(os.environ["CUP_SHARD_COUNT"]))
    check_disk(temp,(6 if shard_mode else 10)*GIB,"before Metal compilation")
    ipa=out/("CH2iOS-"+os.environ["GITHUB_SHA"][:8]+"-run"+os.environ["GITHUB_RUN_NUMBER"]+".ipa")
    # Absolute budget measured from the first workflow step; leave time for
    # cache/log/IPA artifact transfer even when 75k Metal compiles exceed one job.
    left=int(os.environ["CUP_MAC_DEADLINE"])-int(time.time())
    if left<600:raise RuntimeError("Not enough Mac budget")
    from mac_parallel import compile_with_budget
    rc=compile_with_budget(engine,work,ipa,int(os.environ["CUP_MAC_DEADLINE"]))
    if rc:
        save_cache(work,temp/"cup-checkpoint",h)
        raise SystemExit(rc)
    if shard_mode:
        from mac_shards import export_shard
        export_shard(work,temp/"cup-shard",identity(h))
        return
    with zipfile.ZipFile(ipa) as z:
        if z.testzip() is not None:raise RuntimeError("IPA CRC failure")
        names=z.namelist()
        app_plists=[n for n in names if re.fullmatch(r"Payload/[^/]+[.]app/Info[.]plist",n)]
        if len(app_plists)!=1:raise RuntimeError("Invalid IPA")
        info=plistlib.loads(z.read(app_plists[0]))
        if str(info.get("DMTitleID","")).upper()!=C["title_id"]:raise RuntimeError("IPA title mismatch")
        if str(info.get("CFBundleShortVersionString",""))!=C["display_version"]:raise RuntimeError("IPA version mismatch")
        app_prefix=app_plists[0].rsplit("/",1)[0]+"/"
        lower_prefix=app_prefix.lower()
        forbidden=[n for n in names if n.lower().startswith(lower_prefix) and (n.lower().endswith("/romfs.img") or n.lower().startswith(lower_prefix+"aoc/") or n.lower().startswith(lower_prefix+"romfs/"))]
        inventory=work/"logs/ipa-inventory.json"
        inventory.parent.mkdir(parents=True,exist_ok=True)
        inventory.write_text(json.dumps({"ipa":ipa.name,"size":ipa.stat().st_size,"entries":[{"name":i.filename,"size":i.file_size} for i in z.infolist()],"forbidden":forbidden},indent=2))
        if forbidden:raise RuntimeError("Thin IPA contains game assets: "+repr(forbidden[:10]))
        if app_prefix+"romfs.id" not in names:raise RuntimeError("Missing external RomFS identity")
        if info.get("DMLanguage")!=C["language"]:raise RuntimeError("IPA language mismatch: "+repr(info.get("DMLanguage")))
        from player_features import validate_launcher
        validate_launcher(json.loads(z.read(app_prefix+"dm/launcher.json")))
        from native_resolution import verify_macho
        verify_macho(z.read(app_prefix+info["CFBundleExecutable"]))
    (out/"build-report.json").write_text(json.dumps({**{k:C[k] for k in ("project","title_id","package_version","engine_pin","patch_id")}, "github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(ipa),"ipa_size":ipa.stat().st_size,"romfs_sha256":h["romfs"]["sha256"],"aoc_sha256":h["aoc"]["sha256"],"shader_count":h["shader_count"],"gpu":"none","language":C["language"],"external_aoc":True,"external_romfs":True,"reuse_shards_run_id":h.get("reuse_shards_run_id"),"device_validation":False,"extended_va_required":False,"launcher_missing_romfs":"deferred boot; refresh and validated Play","game_directory":"games/"+C["title_id"],"player_features":{"quit":"graceful host shutdown","fps":"30/60/120 adaptive experimental","resolution":"nine-site signed Unity native render / allocation patch and Metal output; device validation pending","hdr":"BT.2446 with iOS system mapping or live EDR; not native game HDR"},"launcher_device_validation":False},indent=2))
if __name__=="__main__":main()
