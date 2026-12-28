#!/usr/bin/env python3
"""Extract two existing private ZIP members into verified, standalone Drive files."""
import hashlib,json,os,pathlib,shutil,time,zipfile,zlib
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload,MediaFileUpload
from googleapiclient.errors import HttpError
PARENT="1yP1Kd0DZip3_KwbzYnmZVyWgDslQh7TW"
SOURCE="1co1d9flX8Por5AIz3cZ6VSiHMi5L-kX7"
ZIP_SIZE=9240329970
ZIP_SHA="ad87d98d93e89e7c0907ddeea3d015d0155459d4a2956173901339fa62da78f6"
FILES={
    "localize.cpk":("18Q6DsLCDI1noLkoRk0xKvxfz3UtJ7MdJ",5287539936,"0924da95a1e4c0766ad54a645427f46f9bd762cc2525fd1f6f170ea614ba7070"),
    "resource.cpk":("1bwn-bBjV7zisHXJ3heQarta6B5quHerb",3952789648,"ebcf801a3e152f6d5920e218355e2b0955b410a55e841618f98cbad1de4f4041"),
}
ROOT=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-assets-extract"
CHUNK=64*1024**2
FIELDS="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)"
def log(msg):print(msg,flush=True)
def prog(label,n,total,start):
    dt=max(.001,time.monotonic()-start);speed=n/dt;eta=(total-n)/speed if speed else 0
    p=n/total
    log(f"{label} [{'#'*int(24*p)}{'.'*(24-int(24*p))}] {100*p:6.2f}% | {n/1024**3:.2f}/{total/1024**3:.2f} GiB | {speed/1024**2:.2f} MiB/s | ETA {eta:.0f}s")
def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for data in iter(lambda:f.read(CHUNK),b""):h.update(data)
    return h.hexdigest()
def main():
    ROOT.mkdir(exist_ok=True)
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON")),scopes=["https://www.googleapis.com/auth/drive"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    def meta(fid):return api.files().get(fileId=fid,fields=FIELDS,supportsAllDrives=True).execute(num_retries=5)
    def private(m):
        if PARENT not in m.get("parents",[]) or m.get("trashed") or any(p.get("type") in {"anyone","domain"} for p in m.get("permissions",[])):
            raise RuntimeError("Unexpected file parent, sharing or trash status: "+m["name"])
    def complete(name):
        fid,size,sha=FILES[name];m=meta(fid);private(m)
        return m["name"]==name and int(m.get("size",0))==size and m.get("sha256Checksum")==sha
    log("[1/5] Check exact private source and destinations")
    all_done=all(complete(n) for n in FILES)
    source=meta(SOURCE)
    if PARENT not in source.get("parents",[]) or source["name"]!="SSSS-assets.zip" or int(source.get("size",0))!=ZIP_SIZE or source.get("sha256Checksum")!=ZIP_SHA:
        raise RuntimeError("Source identity mismatch")
    if not all_done:
        private(source)
        if shutil.disk_usage(ROOT).free<ZIP_SIZE+max(v[1] for v in FILES.values())+512*1024**2:raise RuntimeError("Insufficient runner storage")
        archive=ROOT/"SSSS-assets.zip"
        log("[2/5] Download ZIP to isolated Linux runner")
        start=time.monotonic()
        with archive.open("wb") as f:
            downloader=MediaIoBaseDownload(f,api.files().get_media(fileId=SOURCE,supportsAllDrives=True),chunksize=CHUNK)
            done=False
            while not done:
                status,done=downloader.next_chunk(num_retries=5)
                if status:prog("ZIP download",status.resumable_progress,ZIP_SIZE,start)
        if archive.stat().st_size!=ZIP_SIZE or digest(archive)!=ZIP_SHA:raise RuntimeError("ZIP integrity mismatch")
        log("[3/5] Extract and verify each CPK, then upload independently")
        with zipfile.ZipFile(archive) as z:
            if sorted(z.namelist())!=sorted(FILES):raise RuntimeError("Unexpected ZIP members")
            for name,(fid,size,sha) in FILES.items():
                if complete(name):log(name+" already verified; skip");continue
                m=meta(fid);private(m)
                if m["name"]!=name+".pending":raise RuntimeError("Refusing to overwrite non-pending file")
                info=z.getinfo(name)
                if info.file_size!=size:raise RuntimeError("Unexpected member size: "+name)
                out=ROOT/name;h=hashlib.sha256();n=0;start=time.monotonic()
                with z.open(info) as src,out.open("wb") as dst:
                    while True:
                        data=src.read(CHUNK)
                        if not data:break
                        h.update(data);dst.write(data);n+=len(data);prog("Extract "+name,n,size,start)
                if n!=size or h.hexdigest()!=sha:raise RuntimeError("CPK checksum mismatch: "+name)
                with out.open("rb") as f:
                    if f.read(4)!=b"CPK ":raise RuntimeError("Wrong CPK header")
                req=api.files().update(fileId=fid,body={"name":name,"mimeType":"application/octet-stream"},media_body=MediaFileUpload(str(out),mimetype="application/octet-stream",chunksize=CHUNK,resumable=True),fields=FIELDS,supportsAllDrives=True)
                start=time.monotonic();result=None
                while result is None:
                    status,result=req.next_chunk(num_retries=5)
                    if status:prog("Upload "+name,status.resumable_progress,size,start)
                if not complete(name):raise RuntimeError("Drive readback mismatch: "+name)
                log("VERIFIED "+name+" "+sha);out.unlink()
        archive.unlink()
    else:log("[2-3/5] Both CPK files already verified")
    log("[4/5] Verify BOTH complete files before changing ZIP")
    for name in FILES:
        if not complete(name):raise RuntimeError("CPK verification failed: "+name)
    log("[5/5] Move original ZIP to recoverable trash, never permanently delete")
    trashed=False;reason=None
    try:
        if not source.get("trashed"):
            api.files().update(fileId=SOURCE,body={"trashed":True},fields="id,trashed",supportsAllDrives=True).execute(num_retries=3)
        trashed=bool(meta(SOURCE).get("trashed"))
    except HttpError as exc:
        reason=f"Drive refused trash operation (HTTP {exc.resp.status}); original ZIP retained."
        log(reason)
    report={"files":[{"name":n,"id":v[0],"bytes":v[1],"sha256":v[2],"verified":True} for n,v in FILES.items()],"source_zip_trashed":trashed,"cleanup_note":reason}
    pathlib.Path("ssss-assets-result.json").write_text(json.dumps(report,indent=2))
    log("SSSS_CPK_EXTRACTION_OK "+json.dumps(report))
if __name__=="__main__":main()
