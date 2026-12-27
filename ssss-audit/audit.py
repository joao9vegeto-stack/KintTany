"""Static PE inventory; preserve unverified candidates, never export Steam overrides."""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
import zipfile
import pefile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]/"ssss"))
import transfer as t

UPDATE_ID = "1mHZLTjh2tgCGvaUA-WIqLPXFEGC5Yzkn"
UPDATE_SIZE = 7570063
UPDATE_SHA = "5bdbc4f23992037a9a6be3f5d1a48764e5588374047a61626575124c33f3137a"
DEST = "1qnTeHgp72UQV-2EBgnnRHoy2fdWtX9hG"
CAP = 128*1024**2
ALLOW = {"ssss.exe":"candidates/SSSS.exe",
         "sdkencryptedappticket.dll":"candidates/sdkencryptedappticket.dll"}
REPORT = "binary-inventory.json"
UPDATE_REPORT = "update-inventory.json"

def text_bytes(value):
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)

def pe_info(path):
    meta = {"bytes":path.stat().st_size,"sha256":t.digest(path)}
    if path.suffix.lower() not in {".exe",".dll",".cdx"}:
        return meta
    if meta["bytes"] > CAP:
        meta["parse_error"]="PE exceeds inspection limit"
        return meta
    pe = None
    try:
        pe=pefile.PE(str(path),fast_load=True)
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        meta.update(machine=hex(pe.FILE_HEADER.Machine),
                    timestamp=pe.FILE_HEADER.TimeDateStamp,
                    image_base=hex(pe.OPTIONAL_HEADER.ImageBase),
                    entrypoint=hex(pe.OPTIONAL_HEADER.AddressOfEntryPoint),
                    signature_table_present=bool(pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size),
                    imports=[{"dll":text_bytes(d.dll),
                              "symbols":[text_bytes(i.name) if i.name else "#"+str(i.ordinal)
                                         for i in d.imports]}
                             for d in getattr(pe,"DIRECTORY_ENTRY_IMPORT",[])],
                    delay_imports=[text_bytes(d.dll) for d in getattr(pe,"DIRECTORY_ENTRY_DELAY_IMPORT",[])])
        fixed = getattr(pe,"VS_FIXEDFILEINFO",[])
        if fixed:
            v=fixed[0]
            meta["file_version"]=".".join(map(str,[v.FileVersionMS>>16,v.FileVersionMS&65535,
                                                   v.FileVersionLS>>16,v.FileVersionLS&65535]))
        meta["pe_valid"]=True
    except (pefile.PEFormatError, ValueError, IndexError, AttributeError) as e:
        meta["pe_valid"]=False
        meta["parse_error"]=type(e).__name__
    finally:
        if pe is not None:
            pe.close()
    return meta

def update_info():
    from googleapiclient.http import MediaIoBaseDownload
    t.log("[1/2] Retrieve existing update package for static inspection only")
    api=t.drive(True)
    meta=api.files().get(fileId=UPDATE_ID,fields="id,size,parents,sha256Checksum,trashed",
                         supportsAllDrives=True).execute(num_retries=5)
    if (meta.get("trashed") or int(meta["size"])!=UPDATE_SIZE or
        t.SOURCE_PARENT not in meta.get("parents",[]) or
        meta.get("sha256Checksum") not in (None,UPDATE_SHA)):
        raise RuntimeError("Update identity mismatch")
    path=t.ROOT/"update-source.exe"
    with path.open("wb") as f:
        d=MediaIoBaseDownload(f,api.files().get_media(fileId=UPDATE_ID,supportsAllDrives=True),
                              chunksize=t.CHUNK)
        done=False
        while not done:
            _,done=d.next_chunk(num_retries=5)
    if path.stat().st_size!=UPDATE_SIZE or t.digest(path)!=UPDATE_SHA:
        raise RuntimeError("Update checksum mismatch")
    report=pe_info(path)
    report.update(status="unverified third-party update package; not applied or executed")
    (t.ROOT/UPDATE_REPORT).write_text(json.dumps(report,indent=2),encoding="utf-8")
    path.unlink()
    t.log("[2/2] Update metadata recorded; installer not executed")

def inventory():
    if "GOOGLE_SERVICE_ACCOUNT_JSON" in os.environ:
        raise RuntimeError("Unexpected Drive credential")
    t.log("[1/5] Recover verified source ISO")
    folder,_=t.artifact("ssss-input",["data.enc","key.bin","return-public.pem"],60*60)
    iso=t.ROOT/"source.iso"
    t.unseal(folder/"data.enc",iso,t.ROOT/"windows-private.pem",folder/"key.bin")
    if iso.stat().st_size!=t.SOURCE_SIZE or t.digest(iso)!=t.SOURCE_SHA:
        raise RuntimeError("ISO checksum mismatch")
    media=t.ROOT/"media"
    media.mkdir(exist_ok=True)
    seven=shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe"
    subprocess.run([seven,"x",str(iso),"-o"+str(media),"-y"],check=True,timeout=600)
    t.log("[2/5] Install base in disposable environment; no game launch requested")
    install=t.ROOT/"installed"
    install.mkdir(exist_ok=True)
    setup=media/"setup.exe"
    env={k:v for k,v in os.environ.items()
         if k.upper() not in {"GH_TOKEN","GITHUB_TOKEN","ACTIONS_RUNTIME_TOKEN",
             "ACTIONS_ID_TOKEN_REQUEST_TOKEN","ACTIONS_ID_TOKEN_REQUEST_URL",
             "GOOGLE_SERVICE_ACCOUNT_JSON"}}
    subprocess.run([str(setup),"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART",
                    "/SP-","/NOICONS","/TASKS=","/DIR="+str(install),
                    "/LOG="+str(t.ROOT/"setup.log")],
                    cwd=media,env=env,check=True,timeout=90*60)
    t.log("[3/5] Inspect installed PE files, versions, imports and hashes")
    found={}
    entries=[]
    for path in sorted(install.rglob("*")):
        if not path.is_file() or not path.resolve().is_relative_to(install.resolve()):
            continue
        if path.suffix.lower() not in {".exe",".dll",".cdx",".ini"}:
            continue
        if len(entries)>=512:
            raise RuntimeError("Inventory limit exceeded")
        name=path.name.lower()
        info=pe_info(path)
        info.update(path=path.relative_to(install).as_posix())
        entries.append(info)
        if name in ALLOW and info.get("pe_valid") and info["bytes"]<=CAP:
            if name in found:
                raise RuntimeError("Ambiguous candidate: "+name)
            found[name]=(path,info)
    report={"source_sha256":t.SOURCE_SHA,
            "provenance":"unverified third-party base installation; not authenticated as official",
            "steam_components":"inventory only; no Steam API overrides or CDX files exported",
            "missing_candidates":sorted(set(ALLOW)-set(found)),
            "files":entries,
            "candidates":{ALLOW[k]:v[1]["sha256"] for k,v in found.items()}}
    t.log(f"[4/5] Create archive with {len(found)} candidate(s) and metadata for {len(entries)} files")
    archive=t.ROOT/"binary-candidates.zip"
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED) as z:
        z.writestr(REPORT,json.dumps(report,indent=2))
        for k,(path,_) in sorted(found.items()):
            z.write(path,ALLOW[k])
    t.log("[5/5] Encrypt output; no CPKs, Steam overrides, or plaintext artifacts")
    publish=t.ROOT/"binary-publish"
    publish.mkdir(exist_ok=True)
    t.seal(archive,publish/"data.enc",folder/"return-public.pem",publish/"key.bin")

def receive():
    from googleapiclient.http import MediaFileUpload
    t.log("[1/4] Receive encrypted inventory")
    folder,_=t.artifact("ssss-bin-output",["data.enc","key.bin"],155*60)
    archive=t.ROOT/"binary-candidates.zip"
    t.unseal(folder/"data.enc",archive,t.ROOT/"trusted-private.pem",folder/"key.bin")
    t.log("[2/4] Verify archive allowlist, hashes and candidate provenance")
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or REPORT not in names or not set(names)<={REPORT,*ALLOW.values()}:
            raise RuntimeError("Unexpected archive contents")
        if z.getinfo(REPORT).file_size>8*1024**2:
            raise RuntimeError("Inventory report exceeds limit")
        report=json.loads(z.read(REPORT))
        candidates=report["candidates"]
        if set(candidates)!=set(names)-{REPORT} or report["source_sha256"]!=t.SOURCE_SHA:
            raise RuntimeError("Inventory identity mismatch")
        for name,sha in candidates.items():
            if z.getinfo(name).file_size>CAP:
                raise RuntimeError("Candidate exceeds size limit")
            h=hashlib.sha256()
            with z.open(name) as f:
                if f.read(2)!=b"MZ":
                    raise RuntimeError("Candidate lacks PE signature")
                h.update(b"MZ")
                for block in iter(lambda:f.read(t.CHUNK),b""):
                    h.update(block)
            if h.hexdigest()!=sha:
                raise RuntimeError("Candidate checksum mismatch")
            t.log("Verified candidate: "+name+" (original provenance NOT verified)")
    with zipfile.ZipFile(archive,"a",compression=zipfile.ZIP_STORED) as z:
        z.write(t.ROOT/UPDATE_REPORT,UPDATE_REPORT)
    sha=t.digest(archive)
    api=t.drive(False)
    meta=api.files().get(fileId=DEST,fields="id,name,parents,trashed",
                         supportsAllDrives=True).execute(num_retries=5)
    if (meta.get("trashed") or t.DEST_PARENT not in meta.get("parents",[])
        or meta.get("name")!="SSSS-binary-audit.pending"):
        raise RuntimeError("Unexpected destination; refusing overwrite")
    t.log("[3/4] Upload privately to user-owned Drive file")
    req=api.files().update(fileId=DEST,body={"name":"SSSS-binary-audit.zip","mimeType":"application/zip"},
        media_body=MediaFileUpload(str(archive),mimetype="application/zip",chunksize=t.CHUNK,resumable=True),
        fields="id,name,size,sha256Checksum,parents",supportsAllDrives=True)
    start=time.monotonic()
    response=None
    while response is None:
        status,response=req.next_chunk(num_retries=5)
        if status:
            t.progress("Drive upload",status.resumable_progress,archive.stat().st_size,start)
    if (int(response["size"])!=archive.stat().st_size or
        response.get("sha256Checksum") not in (None,sha) or
        t.DEST_PARENT not in response.get("parents",[])):
        raise RuntimeError("Upload verification failed")
    t.log("[4/4] DRIVE_BINARY_AUDIT_OK SHA256 "+sha)
    t.log("Missing candidates: "+", ".join(report["missing_candidates"]))

if __name__=="__main__":
    {"update-info":update_info,"inventory":inventory,"receive":receive}[sys.argv[1]]()
