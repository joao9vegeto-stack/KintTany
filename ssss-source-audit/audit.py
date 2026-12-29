#!/usr/bin/env python3
"""Private archive inspection. Do not execute extracted binaries."""
import collections, hashlib, json, os, pathlib, re, shutil, subprocess, tempfile, time
import pefile
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseDownload

NAME="Saint-Seiya-Soldiers-Soul.rar"
SIZE=4281651904
SHA="2a5c00d85f9113e83271d6d2a3f32c1c95881f585e6202e8647a8bacc02849da"
BASE_EXE="509b87df38ca29c3e04b94c11f05edf89782d8efd1175147e9ee8d65485747ac"
BASE_STEAM="8dd27c5e60e8c054fb3eee536f868a0e40f1cbb920f13912385e821479b8a5a0"
LIMIT=128*1024**2
OUT=pathlib.Path("build-source-audit")

def drive():
    creds=service_account.Credentials.from_service_account_info(
        json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON")),
        scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive","v3",credentials=creds,cache_discovery=False)

def resolve(api):
    matches=[];token=None
    while True:
        p=api.files().list(q="name = '"+NAME+"' and trashed = false",
            fields="nextPageToken,files(id,name,size,sha256Checksum,trashed)",
            pageSize=100,pageToken=token,supportsAllDrives=True,
            includeItemsFromAllDrives=True).execute(num_retries=4)
        matches.extend(m for m in p.get("files",[]) if int(m.get("size",0))==SIZE and m.get("sha256Checksum")==SHA)
        token=p.get("nextPageToken")
        if not token:break
    if len(matches)!=1:raise RuntimeError("Exact shared archive absent or ambiguous; check service-account access")
    return matches[0]["id"]

def download(api,id,p):
    start=time.monotonic();last=0
    with p.open("wb") as f:
        d=MediaIoBaseDownload(f,api.files().get_media(fileId=id,supportsAllDrives=True),chunksize=64*1024**2)
        done=False
        while not done:
            s,done=d.next_chunk(num_retries=5)
            if s:
                n=s.resumable_progress
                if n-last>=64*1024**2 or done:
                    speed=n/max(time.monotonic()-start,.01)
                    print(f"Download {100*n/SIZE:.2f}% | {n/1024**2:.1f} MiB | {speed/1024**2:.1f} MiB/s | ETA {max(SIZE-n,0)/max(speed,1):.0f}s",flush=True)
                    last=n
    with p.open("rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
    if p.stat().st_size!=SIZE or sha!=SHA:raise RuntimeError("Source archive SHA-256 mismatch")
    print("SOURCE_SHA256_OK",flush=True)

def listing(tool,p):
    result=subprocess.run([tool,"l","-slt","-ba",str(p)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=180)
    rows=[]
    for block in re.split(r"\r?\n\r?\n",result.stdout.decode("utf-8","replace")):
        pairs=dict(line.split(" = ",1) for line in block.splitlines() if " = " in line)
        if "Path" in pairs and "Size" in pairs and pairs["Size"].isdigit():
            if pairs.get("Folder")=="+" or pairs.get("Attributes","").startswith("D"):continue
            rows.append((pairs["Path"],int(pairs["Size"]),pairs.get("Encrypted")=="+" ))
    if not rows:raise RuntimeError("No readable archive entries")
    return rows

def basename(s):return s.replace("\\","/").rsplit("/",1)[-1].lower()
def select(rows):
    allowed={"ssss.exe","steam_api.dll","steam_api64.dll","steamclient.dll","steamclient64.dll",
             "sdkencryptedappticket.dll","msvcr100.dll","msvcp100.dll","eboot.bin","default.xex",
             "param.sfo","libssss.so","libssss_v80.so","steam_appid.txt"}
    found=[x for x in rows if basename(x[0]) in allowed]
    if len(found)>32:raise RuntimeError("Too many candidate binary entries")
    return found

def extract(tool,p,member,size):
    # Never unpack arbitrary filesystem paths. 7-Zip emits a single named
    # member to stdout; wildcard expansion is disabled. No executable launch.
    if size>LIMIT or size<0 or member.startswith("-") or "\x00" in member:raise ValueError("Entry outside inspection bounds")
    r=subprocess.Popen([tool,"x","-so","-spd","-y",str(p),member],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    try:
        data=r.stdout.read(size+1)
        if len(data)!=size:raise RuntimeError("Unexpected member size")
        if r.wait(timeout=120)!=0:raise RuntimeError("Member extraction failed")
        return data
    finally:
        if r.poll() is None:r.kill();r.wait()

def classify(name,data):
    h=hashlib.sha256(data).hexdigest()
    row={"name":name,"size":len(data),"sha256":h,"matches_current_exe":h==BASE_EXE,
         "matches_previously_examined_steam_dll":h==BASE_STEAM}
    if data[:2]==b"MZ":
        try:
            pe=pefile.PE(data=data,fast_load=True)
            pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY[k] for k in (
                "IMAGE_DIRECTORY_ENTRY_IMPORT","IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT","IMAGE_DIRECTORY_ENTRY_EXPORT")])
            dirs={}
            for k in ("DIRECTORY_ENTRY_IMPORT","DIRECTORY_ENTRY_DELAY_IMPORT"):
                dirs[k]={d.dll.decode("ascii","replace").lower():len(d.imports) for d in getattr(pe,k,[])}
            row.update(format="PE",machine=hex(pe.FILE_HEADER.Machine),bits=32 if pe.OPTIONAL_HEADER.Magic==0x10b else 64,
                       imports=dirs,steam_api_import_present=any("steam_api.dll" in d or "steam_api64.dll" in d for d in dirs.values()),
                       steam_init_import_present=any(i.name==b"SteamAPI_Init" for k in dirs for d in getattr(pe,k,[]) for i in d.imports),
                       export_count=len(getattr(getattr(pe,"DIRECTORY_ENTRY_EXPORT",None),"symbols",[])),
                       certificate_table_present=bool(pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size))
            pe.close()
        except pefile.PEFormatError:row["format"]="invalid PE"
    elif data.startswith(b"\x7fELF"):row["format"]="ELF"
    elif data.startswith(b"SCE\x00"):row["format"]="Sony SELF"
    elif data.startswith(b"XEX2"):row["format"]="Xbox XEX"
    else:row["format"]="other"
    return row


def verify_platform_pair(exe,dll,root):
    """Compare actual declared PE import/export ABI; verify Authenticode.
    Never execute a binary or infer a license from signature/export coverage.
    """
    report={"same_exe_as_aot":hashlib.sha256(exe).hexdigest()==BASE_EXE,
            "dll_sha256":hashlib.sha256(dll).hexdigest(),
            "authorization_verified":False,"gameplay_verified":False}
    with pefile.PE(data=exe) as game, pefile.PE(data=dll) as steam:
        required=[i for d in game.DIRECTORY_ENTRY_IMPORT
                  if d.dll.lower()==b"steam_api.dll" for i in d.imports]
        exported=getattr(getattr(steam,"DIRECTORY_ENTRY_EXPORT",None),"symbols",[])
        by_name={e.name:e for e in exported if e.name is not None}
        by_ord={e.ordinal:e for e in exported}
        coverage=[]
        for i in required:
            e=by_name.get(i.name) if i.name is not None else by_ord.get(i.ordinal)
            section=steam.get_section_by_rva(e.address) if e is not None and not e.forwarder else None
            executable=bool(section is not None and section.Characteristics & 0x20000000)
            coverage.append({"name":i.name.decode("ascii","replace") if i.name else "ordinal "+str(i.ordinal),
                             "present":e is not None,"forwarded":bool(e and e.forwarder),
                             "executable_section":executable})
        report.update(machine_compatible=game.FILE_HEADER.Machine==steam.FILE_HEADER.Machine==0x14c,
                      direct_imports=len(required),matched=sum(x["present"] for x in coverage),
                      executable_exports=sum(x["executable_section"] for x in coverage),
                      import_export_coverage=coverage)
        report["certificate_table_present"]=bool(steam.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size)
    tool=shutil.which("osslsigncode")
    if not tool:raise RuntimeError("Authenticode verifier unavailable")
    path=root/"candidate-steam-api.dll";path.write_bytes(dll)
    try:
        p=subprocess.run([tool,"verify","-CAfile","/etc/ssl/certs/ca-certificates.crt","-in",str(path)],
                         stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90,check=False)
        msg=p.stdout.decode("utf-8","replace")
        # Only verifier output, never user-controlled file paths or binary bytes.
        report["authenticode_exit_code"]=p.returncode
        report["authenticode_verified_with_system_trust"]=p.returncode==0
        report["authenticode_summary"]=msg.replace(str(path),"<candidate>")[:16000]
    finally:path.unlink(missing_ok=True)
    print("PLATFORM_PAIR_REPORT",json.dumps(report),flush=True)
    return report

def main():
    OUT.mkdir(exist_ok=True)
    tool=shutil.which("7z") or shutil.which("7zz")
    if not tool:raise RuntimeError("7-Zip is not installed")
    print("[1/5] Locate exact private archive",flush=True)
    api=drive();id=resolve(api)
    with tempfile.TemporaryDirectory(prefix="ssss-source-") as td:
        p=pathlib.Path(td)/"source.rar"
        if shutil.disk_usage(td).free<SIZE+512*1024**2:raise RuntimeError("Insufficient runner disk space")
        print("[2/5] Download with SHA-256 verification",flush=True)
        download(api,id,p)
        print("[3/5] List archive metadata",flush=True)
        rows=listing(tool,p)
        names=[basename(n) for n,_,_ in rows]
        report={"archive_sha256":SHA,"archive_verified":True,"entries":len(rows),
                "uncompressed_total":sum(s for _,s,_ in rows),
                "extensions":dict(collections.Counter(pathlib.PurePosixPath(n).suffix.lower() for n in names).most_common(30)),
                "platform_markers":{"windows":any(n.endswith(".exe") for n in names),
                    "ps3": "eboot.bin" in names and "param.sfo" in names,
                    "xbox360":"default.xex" in names,
                    "android":any(n.endswith(".apk") or n=="libssss.so" for n in names)},
                "cpk_count":sum(n.endswith(".cpk") for n in names),"candidates":[],
                "provenance_verified":False,"authorization_verified":False,"gameplay_verified":False}
        (OUT/"archive-audit.json").write_text(json.dumps(report,indent=2))
        print("[4/5] Inspect bounded candidate binaries without executing them",flush=True)
        candidates=select(rows)
        pair={}
        for i,(n,size,encrypted) in enumerate(candidates,1):
            print(f"[{i}/{len(candidates)}] {basename(n)} | {size} bytes",flush=True)
            if encrypted or size>LIMIT:
                item={"name":basename(n),"size":size,"status":"not inspected: encrypted or oversized"}
            else:
                try:
                    data=extract(tool,p,n,size)
                    item=classify(basename(n),data)
                    key=basename(n)
                    if key in {"ssss.exe","steam_api.dll"}:
                        if key in pair:raise RuntimeError("Ambiguous platform pair")
                        pair[key]=data
                except (ValueError,RuntimeError,subprocess.TimeoutExpired) as e:item={"name":basename(n),"size":size,"status":"inspection failed","reason":str(e)}
            report["candidates"].append(item)
            (OUT/"archive-audit.json").write_text(json.dumps(report,indent=2))
        print("[5/5] Verify imported exports and Authenticode; discard private files",flush=True)
        if set(pair)=={"ssss.exe","steam_api.dll"}:
            report["platform_pair"]=verify_platform_pair(pair["ssss.exe"],pair["steam_api.dll"],pathlib.Path(td))
        else:
            report["platform_pair"]={"status":"missing candidate pair","authorization_verified":False}
        (OUT/"archive-audit.json").write_text(json.dumps(report,indent=2))
        print("SSSS_NEW_SOURCE_AUDIT",json.dumps(report),flush=True)
if __name__=="__main__":main()
