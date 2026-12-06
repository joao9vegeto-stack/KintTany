#!/usr/bin/env python3
"""Read one base NSP from Drive/darksiders2."""
from __future__ import annotations
import hashlib
import re
import sys
from pathlib import Path

TITLE_ID = "010071800BA98000"
GAME_FOLDER_ID = "1HcR1VnsRwrZkQPdNDOaEKOk8eza8DPSv"
FOLDER_MIME = "application/vnd.google-apps.folder"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from drive_chunks import download_drive_file

def fail(message):
    raise RuntimeError("[D2DE2iOS input] " + message)

def list_children(api, folder):
    items, token = [], None
    while True:
        page = api.files().list(q=f"'{folder}' in parents and trashed = false",
            pageSize=1000, pageToken=token, orderBy="name",
            fields="nextPageToken,files(id,name,mimeType,size,md5Checksum,modifiedTime)",
            supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        items.extend(page.get("files", []))
        token = page.get("nextPageToken")
        if not token:
            return items

def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(16 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def validate_required_keys(path):
    """Check the known required key name locally, without logging any key values."""
    if not any(re.fullmatch(r"\s*[A-Za-z0-9_]+\s*=\s*[0-9a-fA-F]{32,64}\s*", line) for line in Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()):
        fail("prod.keys is missing or malformed; use authorized console keys")
    print("Key file format OK; LibHac validates the actual package keys.", flush=True)

def prepare_source(api, drive_folder_id, runtime_root):
    parents = list_children(api, drive_folder_id)
    folders = [x for x in parents if x.get("id") == GAME_FOLDER_ID
        and x.get("name", "").casefold() == "darksiders2"
        and x.get("mimeType") == FOLDER_MIME]
    if len(folders) != 1:
        fail("Drive/darksiders2 missing from the configured project parent")
    children = list_children(api, GAME_FOLDER_ID)
    files = [x for x in children if x.get("mimeType") != FOLDER_MIME and x.get("name", "").lower().endswith((".nsp", ".xci"))]
    filenames = ["base.nsp"]
    if sorted(x["name"].lower() for x in files) != filenames:
        fail(f"Expected only base.nsp: {[x['name'] for x in files]}")
    by_name = {x["name"].lower(): x for x in files}
    local_keys = [x for x in children if x.get("name", "").casefold() == "prod.keys"
                  and x.get("mimeType") != FOLDER_MIME]
    shared_keys = [x for x in parents if x.get("name", "").casefold() == "prod.keys"
                   and x.get("mimeType") != FOLDER_MIME]
    keys = local_keys if local_keys else shared_keys
    if len(keys) != 1:
        fail("Expected exactly one prod.keys in darksiders2 or shared parent")
    root = Path(runtime_root)
    key_path = root / "keys" / "prod.keys"
    download_drive_file(api, keys[0], key_path)
    validate_required_keys(key_path)
    nsp_dir = root / "input-packages"
    nsp_dir.mkdir(parents=True, exist_ok=True)
    records, hashes = {}, set()
    for name in filenames:
        local = nsp_dir / "000_base_darksiders2.nsp"
        item = by_name[name]
        download_drive_file(api, item, local)
        with local.open("rb") as inp:
            if name.endswith(".xci"):
                inp.seek(0x100)
                if inp.read(4) != b"HEAD": fail("Invalid XCI header")
            elif inp.read(4) != b"PFS0":
                fail(f"Invalid NSP/PFS0 file: {name}")
        digest = sha256(local)
        if digest in hashes:
            fail(f"Duplicate NSP content: {name}")
        hashes.add(digest)
        records[name] = {"id": item["id"], "name": name, 
                         "size": local.stat().st_size, "sha256": digest}
    if {x.name for x in nsp_dir.iterdir() if x.suffix.lower() in (".xci", ".nsp")} != {"000_base_darksiders2.nsp"}:
        fail("Stale package files in local cache")
    print(f"[D2DE2iOS] Verified {len(files)} unique source packages", flush=True)
    return {"package_dir": str(nsp_dir), "keys_path": str(key_path),
            "package_count": len(files), "update_nsp_count": 0, "dlc_nsp_count": 0,
            "game_folder_id": GAME_FOLDER_ID,
            "source_files": {"base": records["base.nsp"],
                             "dlcs": []}}
