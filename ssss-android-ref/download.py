import hashlib,json,os,time
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload
ID="1c2HVZJR-6E2XdfWiNSC0AJ9IowUJeZhA"
SIZE=718430375
SHA="0912e52443a2a9786b639d7645953bc53c28ad7c798da3c41e8766f4c3e58629"
c=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
api=build("drive","v3",credentials=c,cache_discovery=False)
m=api.files().get(fileId=ID,fields="id,name,size,sha256Checksum,trashed",supportsAllDrives=True).execute(num_retries=3)
if m.get("trashed") or int(m["size"])!=SIZE or m.get("sha256Checksum") not in (None,SHA):
    raise RuntimeError("Reference Drive file identity mismatch")
p=Path(os.environ["RUNNER_TEMP"])/"ssss-reference.apk"
start=time.monotonic()
with p.open("wb") as f:
    d=MediaIoBaseDownload(f,api.files().get_media(fileId=ID,supportsAllDrives=True),chunksize=32*1024**2)
    done=False
    while not done:
        s,done=d.next_chunk(num_retries=3)
        if s:
            speed=s.resumable_progress/max(.01,time.monotonic()-start)
            print(f"Reference download {s.progress()*100:.1f}% | {speed/1024**2:.1f} MiB/s | ETA {(SIZE-s.resumable_progress)/max(speed,1):.0f}s",flush=True)
with p.open("rb") as f: actual=hashlib.file_digest(f,"sha256").hexdigest()
if actual!=SHA or p.stat().st_size!=SIZE:raise RuntimeError("Reference checksum mismatch")
print("SSSS_REFERENCE_SHA256_OK",flush=True)
