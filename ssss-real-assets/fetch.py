"""Read-only private CPK transfer. No game data is uploaded as an artifact."""
import hashlib,json,os,shutil,time
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
ROOT="1yP1Kd0DZip3_KwbzYnmZVyWgDslQh7TW"
SPECS=[
 ("resource.cpk","1bwn-bBjV7zisHXJ3heQarta6B5quHerb",3952789648,"ebcf801a3e152f6d5920e218355e2b0955b410a55e841618f98cbad1de4f4041"),
 ("localize.cpk","18Q6DsLCDI1noLkoRk0xKvxfz3UtJ7MdJ",5287539936,"0924da95a1e4c0766ad54a645427f46f9bd762cc2525fd1f6f170ea614ba7070")]
def main():
    root=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original"
    assert (root/"SSSS.exe").is_file(),"Original executable not staged"
    required=sum(x[2] for x in SPECS)+3*1024**3
    free=shutil.disk_usage(root).free
    print(f"Asset staging: free {free/1024**3:.2f} GiB; required {required/1024**3:.2f} GiB",flush=True)
    if free<required:raise RuntimeError("Insufficient disk for real data and build; no dummy assets used")
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON")),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    reports=[]
    for index,(name,id,size,expected) in enumerate(SPECS,1):
        m=api.files().get(fileId=id,fields="id,name,size,parents,trashed,sha256Checksum",supportsAllDrives=True).execute(num_retries=5)
        if m.get("trashed") or ROOT not in m.get("parents",[]) or m["name"]!=name or int(m["size"])!=size or m.get("sha256Checksum")!=expected:
            raise RuntimeError("Private source metadata mismatch: "+name)
        dest=root/name;part=root/(name+".partial")
        if dest.exists():raise RuntimeError("Unexpected existing asset")
        started=time.monotonic()
        try:
            with part.open("wb") as f:
                dl=MediaIoBaseDownload(f,api.files().get_media(fileId=id,supportsAllDrives=True),chunksize=64*1024**2)
                done=False
                while not done:
                    st,done=dl.next_chunk(num_retries=5)
                    if st:
                        n=st.resumable_progress;rate=n/max(.01,time.monotonic()-started)
                        print(f"[{index}/2] {name} {100*n/size:.1f}% | {rate/1024**2:.1f} MiB/s | ETA {max(0,size-n)/max(rate,1):.0f}s",flush=True)
            if part.stat().st_size!=size:raise RuntimeError("Incorrect asset length")
            with part.open("rb") as f:
                if f.read(4)!=b"CPK ":raise RuntimeError("Not a CRI CPK archive")
                f.seek(0)
                sha=hashlib.file_digest(f,"sha256").hexdigest()
            if sha!=expected:raise RuntimeError("Asset SHA-256 mismatch")
            part.replace(dest)
            dest.chmod(0o400)
        finally:
            if part.exists():part.unlink()
        reports.append({"name":name,"bytes":size,"sha256":sha,"verified":True})
    out=Path("build-ssss-host");out.mkdir(exist_ok=True)
    (out/"real-assets.json").write_text(json.dumps({"files":reports,"game_data_in_artifacts":False},indent=2))
    print("SSSS_REAL_ASSETS_VERIFIED",json.dumps(reports),flush=True)
if __name__=="__main__":main()
