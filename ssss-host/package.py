#!/usr/bin/env python3
"""Package the experimental ARM64 host; publish only to the private user's Drive.
Never bundle SSSS.exe, Steam DLLs or CPK resources; no public IPA artifact."""
import hashlib,json,os,pathlib,plistlib,shutil,subprocess,sys,time,zipfile
R=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-host"
K=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-kit"
O=pathlib.Path("build-ssss-host")
OUT=R/"ipa"
PARENT="15A_cjEye6luQzy8E7j97BzkbcWrNgv0m"
DEST="1x0UGDiKPrpRxh14zp6vL3vHqS7C4rSII"
BUNDLE="SSSS2iOS.app"
def run(args,**kw):return subprocess.run(args,check=True,**kw)
def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(8*1024**2),b""):h.update(chunk)
    return h.hexdigest()
def report(name,data):
    O.mkdir(exist_ok=True)
    (O/name).write_text(json.dumps(data,indent=2)+"\n")
    print(name,json.dumps(data),flush=True)
def package():
    print("[1/5] Locate the verified native host and inspect bundle",flush=True)
    visual=json.loads((O/"visual-review-gate.json").read_text())
    if visual.get("private_experimental_allowed") is not True or visual.get("commit")!=os.environ.get("GITHUB_SHA") or visual.get("run_id")!=os.environ.get("GITHUB_RUN_ID"):
        raise RuntimeError("Exact private experimental gate missing")
    native=json.loads((O/"native-host.json").read_text())
    if native.get("native_entries",0)<150512 or not native.get("metal_host_linked") or not native.get("entrypoint_linked"):
        raise RuntimeError("Native host validation missing")
    apps=list((R/"ios-build").rglob(BUNDLE))+list((R/"build").rglob(BUNDLE))
    app=next((p for p in apps if (p/"SSSS2iOS").is_file()),None)
    if not app:raise RuntimeError("App not found")
    OUT.mkdir(exist_ok=True)
    payload=OUT/"Payload";payload.mkdir(exist_ok=True)
    staged=payload/BUNDLE
    if staged.exists():shutil.rmtree(staged)
    shutil.copytree(app,staged,symlinks=True)
    p=staged/"Info.plist";info=plistlib.loads(p.read_bytes())
    if info.get("CFBundleExecutable")!="SSSS2iOS" or info.get("MinimumOSVersion")!="26.0":
        raise RuntimeError("Wrong app identity or iOS deployment target")
    if not {1,2}.issubset(set(info.get("UIDeviceFamily",[]))):raise RuntimeError("iPhone support missing")
    info["CFBundleDisplayName"]="Saint Seiya"
    info["CFBundleVersion"]=os.environ.get("GITHUB_RUN_NUMBER","1")
    info["CFBundleShortVersionString"]="0.1.7"
    info["SSSSBuildCommit"]=os.environ.get("GITHUB_SHA","local")
    info["SSSSExperimentalBuild"]=True
    info["SSSSVisualFidelityApproved"]=visual.get("visual_fidelity_approved") is True
    info["CFBundleDevelopmentRegion"]="pt-BR"
    info["UIFileSharingEnabled"]=True;info["LSSupportsOpeningDocumentsInPlace"]=True
    p.write_bytes(plistlib.dumps(info,fmt=plistlib.FMT_XML))
    for f in staged.rglob("*"):
        if f.is_file() and f.suffix.casefold() in {".exe",".dll",".cpk",".nsp",".xci"}:
            raise RuntimeError("Original game binary/data inside app: "+f.name)
    print("[2/5] Extract the original icon from the private PE",flush=True)
    icon="original_pe"
    try:
        run([sys.executable,str(K/"tools/extract_icon.py"),"--exe",str(R/"game/original/SSSS.exe"),"--dest",str(staged)])
    except subprocess.CalledProcessError:
        # If this particular PE has no usable icon, keep the IPA experimental.
        # Make the failure visible in the report, rather than pretending it was extracted.
        icon="not_extracted"
        print("WARNING: original icon unavailable; bundle may show default icon",flush=True)
    # The host emits @2x assets; generate the iPhone @3x variants from the original frame.
    if icon=="original_pe":
        sys.path.insert(0,str(K/"tools"))
        from extract_icon import write_icons
        from PIL import Image
        for n,px in [("Icon-29",87),("Icon-40",120),("Icon-60",180)]:
            f=staged/(n+"@2x.png")
            if f.is_file():
                with Image.open(f) as src:src.resize((px,px),Image.Resampling.LANCZOS).save(staged/(n+"@3x.png"))
    print("[3/5] Ad-hoc sign for downstream legitimate sideload signing",flush=True)
    # No Apple team or provisioning credentials are available in the CI runner.
    # SideStore/other permitted signing flow must replace this signature.
    run(["codesign","--force","--sign","-","--timestamp=none",str(staged)])
    run(["codesign","--verify","--strict",str(staged)])
    desc=subprocess.check_output(["file",str(staged/"SSSS2iOS")],text=True)
    if "Mach-O" not in desc or "arm64" not in desc:raise RuntimeError("Invalid Mach-O")
    print("[4/5] Archive Payload and verify all ZIP members",flush=True)
    name=f"SSSS2iOS-experimental-{os.environ.get('GITHUB_RUN_NUMBER','1')}-{os.environ.get('GITHUB_SHA','local')[:7]}.ipa"
    ipa=OUT/name
    if ipa.exists():ipa.unlink()
    run(["ditto","-c","-k","--keepParent",str(payload),str(ipa)])
    with zipfile.ZipFile(ipa) as z:
        names=z.namelist()
        if f"Payload/{BUNDLE}/SSSS2iOS" not in names or f"Payload/{BUNDLE}/Info.plist" not in names:
            raise RuntimeError("Invalid IPA structure")
        if any(pathlib.PurePosixPath(n).suffix.casefold() in {".exe",".dll",".cpk"} for n in names):
            raise RuntimeError("Original game material in IPA")
        bad=z.testzip()
        if bad:raise RuntimeError("CRC failed")
    print("[5/5] Record verified package metadata",flush=True)
    report("ipa-package.json",{"filename":name,"bytes":ipa.stat().st_size,"sha256":sha(ipa),"icon":icon,
          "device_family":[1,2],"minimum_ios":"26.0","launcher":"Cosmos","signature":"ad-hoc; must be re-signed",
          "original_game_files_included":False,"experimental":True,"visual_fidelity_approved":visual.get("visual_fidelity_approved") is True,"capture_sha256":visual["capture_sha256"],"gameplay_verified":False,"device_launch_verified":False,"private_upload_pending":True})
def upload():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    meta=json.loads((O/"ipa-package.json").read_text())
    ipa=OUT/meta["filename"]
    if not ipa.is_file() or sha(ipa)!=meta["sha256"]:raise RuntimeError("IPA checksum mismatch")
    secret=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    cred=service_account.Credentials.from_service_account_info(secret,scopes=["https://www.googleapis.com/auth/drive"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    fields="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)"
    before=api.files().get(fileId=DEST,fields=fields,supportsAllDrives=True).execute()
    if before.get("trashed") or PARENT not in before.get("parents",[]):raise RuntimeError("Unexpected Drive destination")
    perms=before.get("permissions",[])
    if not perms or any(p.get("type")!="user" for p in perms):raise RuntimeError("Destination is not private")
    if before["name"]!="SSSS2iOS-runtime.pending":
        if before.get("sha256Checksum")==meta["sha256"] and before["name"]==meta["filename"]:
            print("Exact package already uploaded",flush=True)
            report("ipa-upload.json",{"uploaded":True,"id":DEST,"sha256":meta["sha256"],"bytes":meta["bytes"]})
            return
        raise RuntimeError("Refusing to overwrite previously completed IPA")
    media=MediaFileUpload(str(ipa),mimetype="application/octet-stream",chunksize=64*1024**2,resumable=True)
    req=api.files().update(fileId=DEST,body={"name":meta["filename"]},media_body=media,
         fields="id,name,size,sha256Checksum,parents",supportsAllDrives=True)
    start=time.monotonic();result=None
    while result is None:
        st,result=req.next_chunk(num_retries=5)
        if st:
            done=st.resumable_progress;elapsed=max(.001,time.monotonic()-start);rate=done/elapsed
            eta=(meta["bytes"]-done)/rate if rate else 0
            print(f"IPA upload {done}/{meta['bytes']} | {100*st.progress():.1f}% | {rate/1024**2:.2f} MiB/s | ETA {eta:.0f}s",flush=True)
    after=api.files().get(fileId=DEST,fields=fields,supportsAllDrives=True).execute()
    if after.get("sha256Checksum")!=meta["sha256"] or int(after.get("size",0))!=meta["bytes"] or PARENT not in after.get("parents",[]):
        raise RuntimeError("Drive readback verification failed")
    report("ipa-upload.json",{"uploaded":True,"id":DEST,"name":after["name"],"bytes":meta["bytes"],"sha256":meta["sha256"]})
if __name__=="__main__":{"package":package,"upload":upload}[sys.argv[1]]()
