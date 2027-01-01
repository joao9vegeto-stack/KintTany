"""Publish only actual GPU captures to a checked private Drive placeholder.
No game screenshots in public Actions artifacts. Never overwrite completed
reports; no executable or original CPK content included."""
import hashlib,json,os,pathlib,tempfile,zipfile
from PIL import Image,ImageDraw
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
DEST="1cDAnzl3z-XKdjikFAtsBtYh3qoWc41TH"
PARENT="15A_cjEye6luQzy8E7j97BzkbcWrNgv0m"
PENDING="SSSS2iOS-build51-visual-audit.pending"
def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def main():
    source=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-host"/"visual-audit"
    groups=sorted(p for p in source.glob("*") if p.is_dir())
    if not any(list(p.glob("frame-*.ppm")) for p in groups):
        print("SSSS_PRIVATE_VISUAL_AUDIT_NO_CAPTURES",flush=True);return
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        name=f"SSSS2iOS-visual-audit-{os.environ['GITHUB_RUN_NUMBER']}-{os.environ['GITHUB_SHA'][:7]}.zip"
        archive=d/name;count=0
        with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED) as z:
            for i,group in enumerate(groups,1):
                imgs=[]
                for f in [x for n,x in enumerate(sorted(group.glob("frame-*.ppm"))[::-1]) if n<60 or n%3==0][:110][::-1]:
                    try:
                        with Image.open(f) as im:
                            im.load();im=im.convert("RGB")
                        if im.width>640 or im.height>640:continue
                    except OSError:continue
                    jpg=d/(f.stem+".jpg");im.save(jpg,quality=80)
                    z.write(jpg,f"attempt-{i}/{jpg.name}");count+=1
                    im.thumbnail((320,180))
                    imgs.append((f.stem,im))
                # Generated shaders and actual readback evidence remain private.
                # Keep the archive below 10 MB so that it can be reviewed from Drive.
                budget=1024*1024
                for shader in sorted((group/"shaders").glob("*.msl")):
                    size=shader.stat().st_size
                    if size<=0 or size>budget:continue
                    z.write(shader,f"attempt-{i}/shaders/{shader.name}");budget-=size
                # Original game texture previews and DX9 bytecode are private.
                # Preserve their stable resource IDs, not public artifacts.
                budget=3*512*1024
                # Prioritize later resource IDs, particularly battle HUD atlases.
                for f in sorted(group.glob("texture-*.ppm"),key=lambda p:int(p.stem.split("-")[1]),reverse=True)[:1200]:
                    try:
                        with Image.open(f) as im:
                            im.load();im=im.convert("RGB")
                        if im.width>1024 or im.height>1024:continue
                    except OSError:continue
                    jpg=d/(f.stem+".jpg");im.save(jpg,quality=80)
                    if jpg.stat().st_size<=budget:
                        z.write(jpg,f"attempt-{i}/textures/{jpg.name}");budget-=jpg.stat().st_size
                budget=512*1024
                for shader in sorted((group/"shaders").glob("*.dx9")):
                    size=shader.stat().st_size
                    if 0<size<=budget:
                        z.write(shader,f"attempt-{i}/shaders/{shader.name}");budget-=size
                for page in range(0,len(imgs),12):
                    selected=imgs[page:page+12]
                    sheet=Image.new("RGB",(960,4*204),(20,20,20))
                    draw=ImageDraw.Draw(sheet)
                    for j,(label,im) in enumerate(selected):
                        x=j%3*320;y=j//3*204
                        sheet.paste(im,(x,y));draw.text((x+6,y+183),label,fill="white")
                    sheetfile=d/"contact.jpg";sheet.save(sheetfile,quality=90)
                    z.write(sheetfile,f"attempt-{i}/contact-{page//12+1:02}.jpg")
            for file in ("first-frame.json","first-frame-metal.log","first-frame-differential.json","first-frame-differential.log"):
                p=pathlib.Path("build-ssss-host")/file
                if p.is_file():z.write(p,file)
        if not count:raise RuntimeError("No valid complete GPU images")
        digest=sha(archive)
        cred=service_account.Credentials.from_service_account_info(
            json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive"])
        api=build("drive","v3",credentials=cred,cache_discovery=False)
        fields="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)"
        def meta():
            return api.files().get(fileId=DEST,fields=fields,supportsAllDrives=True).execute()
        before=meta()
        if before.get("trashed") or PARENT not in before.get("parents",[]) or not before.get("permissions") or any(p.get("type")!="user" for p in before["permissions"]):
            raise RuntimeError("Private visual destination verification failed")
        if before["name"]!=PENDING:
            if before["name"]==name and before.get("sha256Checksum")==digest:
                pathlib.Path("build-ssss-host/private-visual-evidence.json").write_text(json.dumps({"sha256":digest,"frames":count,"drive_id":DEST,"name":name},indent=2))
                return
            raise RuntimeError("Refusing to overwrite completed visual audit")
        media=MediaFileUpload(str(archive),mimetype="application/zip",resumable=True,chunksize=8*1024*1024)
        req=api.files().update(fileId=DEST,body={"name":name},media_body=media,
            fields="id,name,size,sha256Checksum",supportsAllDrives=True)
        result=None
        while result is None:
            progress,result=req.next_chunk(num_retries=5)
            if progress:print(f"Private visual audit upload {progress.progress()*100:.1f}%",flush=True)
        after=meta()
        if after.get("sha256Checksum")!=digest or int(after.get("size",0))!=archive.stat().st_size or after["name"]!=name or PARENT not in after.get("parents",[]):
            raise RuntimeError("Visual audit checksum/readback mismatch")
        pathlib.Path("build-ssss-host/private-visual-evidence.json").write_text(json.dumps({"sha256":digest,"frames":count,"drive_id":DEST,"name":name},indent=2))
        print("SSSS_PRIVATE_VISUAL_AUDIT_UPLOADED",count,"frames",digest,flush=True)
if __name__=="__main__":
    # Timings first: they must survive a failed or refused upload.
    import runpy
    runpy.run_path(str(pathlib.Path(__file__).resolve().parent/"perf-report.py"),run_name="__main__")
    main()
