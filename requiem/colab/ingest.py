"""Requiem2iOS: three RAR volumes -> one verified NUP in Drive."""
from pathlib import Path
import json, re, shutil
from archive_ingest import download_rar, extract_packages, upload_checked, _remove_verified_rar, file_hashes
from source_archive import GAME_FOLDER_ID, list_children
from drive_chunks import download_drive_file

def ingest(api, urls, root=Path("/content/requiem"), validator=None):
    root=Path(root); root.mkdir(parents=True,exist_ok=True)
    nup=root/"base.nup"
    remotes=[x for x in list_children(api,GAME_FOLDER_ID) if x["name"]=="base.nup"]
    if len(remotes)>1: raise RuntimeError("Duplicate base.nup in requiem")
    if remotes:
        remote=remotes[0]
        download_drive_file(api,remote,nup)
        with nup.open("rb") as f:
            if f.read(4)!=b"NUP\x01": raise RuntimeError("Invalid cached NUP header")
        md5,sha=file_hashes(nup)
        if md5!=remote.get("md5Checksum") or nup.stat().st_size!=int(remote["size"]): raise RuntimeError("Cache integrity mismatch")
        record={"id":remote["id"],"name":"base.nup","size":nup.stat().st_size,"sha256":sha,"md5":md5}
    else:
        if len(urls)!=3 or any(not re.search(r"\.part"+str(i)+r"\.rar(?:\?|$)",u,re.I) for i,u in enumerate(urls,1)):
            raise ValueError("Exactly three ordered RAR URLs required")
        if not nup.exists():
            parts=[root/f"base.part{i}.rar" for i in range(1,4)]
            for url,part in zip(urls,parts): download_rar(url,part)
            if shutil.disk_usage(root).free < sum(x.stat().st_size for x in parts) + 2*2**30: raise RuntimeError("Insufficient local extraction space; RARs retained")
            extracted=extract_packages(parts[0],root/"extracted",".nup",expected=1)[0]
            extracted.rename(nup)
        with nup.open("rb") as f:
            if f.read(4)!=b"NUP\x01": raise RuntimeError("Invalid NUP signature")
        if validator: validator(nup)
        record=upload_checked(api,nup,"base.nup")
    if validator: validator(nup)
    (root/"source.json").write_text(json.dumps(record,indent=2))
    for i in range(1,4): _remove_verified_rar(root/f"base.part{i}.rar")
    print("Verified NUP:",record,flush=True)
    return record
