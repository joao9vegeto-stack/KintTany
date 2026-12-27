"""Private, encrypted asset handoff. Do not run the game or export executables."""
import base64
import hashlib
import io
import json
import os
import pathlib
import secrets
import shutil
import subprocess
import sys
import time
import zipfile

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

ROOT = pathlib.Path(os.environ["RUNNER_TEMP"]) / "ssss"
ROOT.mkdir(parents=True, exist_ok=True)
ATTEMPT = os.environ["GITHUB_RUN_ATTEMPT"]
RUN = os.environ["GITHUB_RUN_ID"]
REPO = os.environ["GITHUB_REPOSITORY"]
SOURCE = "1IePEzzlIEDT7dKm7PG-O0KZfYQp0agZ0"
SOURCE_PARENT = "15A_cjEye6luQzy8E7j97BzkbcWrNgv0m"
SOURCE_SIZE = 2788044800
SOURCE_SHA = "b27459a944a373072e58ac3dc630eb29e5d48c873e37401a4fd34548bfd96b0c"
DEST = "1co1d9flX8Por5AIz3cZ6VSiHMi5L-kX7"
DEST_PARENT = "1yP1Kd0DZip3_KwbzYnmZVyWgDslQh7TW"
ASSETS = {"resource.cpk", "localize.cpk"}
CHUNK = 64 * 1024 * 1024
LIMIT = 16 * 1024**3
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)

def log(msg):
    print(msg, flush=True)

def progress(label, count, total, start):
    elapsed = max(time.monotonic() - start, 0.001)
    speed = count / elapsed
    eta = max(total-count, 0) / max(speed, 1)
    log(f"{label}: {count/1024**3:.2f}/{total/1024**3:.2f} GiB "
        f"({100*count/max(total,1):.1f}%) | {speed/1024**2:.1f} MiB/s | ETA {eta:.0f}s")

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()

def keypair(private_path, public_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
    private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))

def seal(source, dest, public_path, wrapped_path):
    key = secrets.token_bytes(32)
    pub = serialization.load_pem_public_key(public_path.read_bytes())
    wrapped_path.write_bytes(pub.encrypt(key, OAEP))
    nonce = secrets.token_bytes(12)
    ctx = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    total = source.stat().st_size
    start = time.monotonic()
    done = 0
    with source.open("rb") as i, dest.open("wb") as o:
        o.write(nonce)
        for block in iter(lambda: i.read(CHUNK), b""):
            o.write(ctx.update(block))
            done += len(block)
            progress("Encrypt", done, total, start)
        o.write(ctx.finalize())
        o.write(ctx.tag)

def unseal(source, dest, private_path, wrapped_path):
    priv = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
    key = priv.decrypt(wrapped_path.read_bytes(), OAEP)
    total = source.stat().st_size - 28
    if total <= 0 or total > LIMIT:
        raise RuntimeError("Invalid encrypted payload size")
    start = time.monotonic()
    with source.open("rb") as i, dest.open("wb") as o:
        nonce = i.read(12)
        i.seek(-16, 2)
        tag = i.read(16)
        i.seek(12)
        ctx = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        remaining = total
        while remaining:
            block = i.read(min(CHUNK, remaining))
            if not block:
                raise RuntimeError("Truncated ciphertext")
            o.write(ctx.update(block))
            remaining -= len(block)
            progress("Decrypt", total-remaining, total, start)
        o.write(ctx.finalize())
    return key

def artifact(name, expected, timeout):
    name = name + "-" + ATTEMPT
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
               "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    api = "https://api.github.com/repos/" + REPO
    deadline = time.monotonic() + timeout
    found = None
    while time.monotonic() < deadline:
        try:
            r = requests.get(api + f"/actions/runs/{RUN}/artifacts", headers=headers,
                             params={"name": name, "per_page": 100}, timeout=30)
            r.raise_for_status()
            found = next((x for x in r.json()["artifacts"]
                          if x["name"] == name and not x["expired"]), None)
            if found:
                break
        except requests.RequestException:
            pass
        log(f"Waiting for {name}...")
        time.sleep(20)
    if not found:
        raise RuntimeError("Timed out waiting for artifact " + name)
    folder = ROOT / name
    folder.mkdir(exist_ok=True)
    archive = folder / "transport.zip"
    total = int(found["size_in_bytes"])
    if total > LIMIT:
        raise RuntimeError("Oversized artifact")
    for attempt in range(4):
        try:
            start = time.monotonic()
            count = 0
            with requests.get(api + f"/actions/artifacts/{found['id']}/zip",
                              headers=headers, timeout=(30, 180), stream=True) as r:
                r.raise_for_status()
                with archive.open("wb") as out:
                    for block in r.iter_content(chunk_size=8*1024*1024):
                        if not block:
                            continue
                        out.write(block)
                        count += len(block)
                        if count > LIMIT:
                            raise RuntimeError("Oversized download")
                        if count % CHUNK == 0:
                            progress("Artifact download", count, total, start)
            with zipfile.ZipFile(archive) as z:
                if sorted(z.namelist()) != sorted(expected):
                    raise RuntimeError("Unexpected transport archive members")
                for item in expected:
                    info = z.getinfo(item)
                    if info.file_size > LIMIT:
                        raise RuntimeError("Oversized transport member")
                    with z.open(item) as src, (folder/item).open("wb") as dst:
                        shutil.copyfileobj(src, dst, CHUNK)
            archive.unlink()
            return folder, found["id"]
        except (requests.RequestException, zipfile.BadZipFile, OSError):
            if attempt == 3:
                raise
            time.sleep(10*(attempt+1))
    raise RuntimeError("Artifact download failed")

def drive(readonly):
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    info = json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    scope = "https://www.googleapis.com/auth/drive" + (".readonly" if readonly else "")
    creds = service_account.Credentials.from_service_account_info(info, scopes=[scope])
    return build("drive", "v3", credentials=creds, cache_discovery=False)

def get_source():
    from googleapiclient.http import MediaIoBaseDownload
    api = drive(True)
    m = api.files().get(fileId=SOURCE, fields="id,name,size,parents,sha256Checksum,trashed",
                       supportsAllDrives=True).execute(num_retries=5)
    if (m.get("trashed") or SOURCE_PARENT not in m.get("parents", [])
            or int(m["size"]) != SOURCE_SIZE
            or (m.get("sha256Checksum") and m["sha256Checksum"] != SOURCE_SHA)):
        raise RuntimeError("ISO identity mismatch")
    iso = ROOT / "source.iso"
    start = time.monotonic()
    with iso.open("wb") as f:
        d = MediaIoBaseDownload(f, api.files().get_media(fileId=SOURCE, supportsAllDrives=True),
                                chunksize=CHUNK)
        done = False
        while not done:
            status, done = d.next_chunk(num_retries=5)
            if status:
                progress("Drive ISO download", status.resumable_progress, SOURCE_SIZE, start)
    if iso.stat().st_size != SOURCE_SIZE or digest(iso) != SOURCE_SHA:
        raise RuntimeError("ISO size or SHA-256 mismatch")
    return iso

def prepare():
    log("[1/4] Wait for isolated Windows public key")
    folder, _ = artifact("ssss-win-key", ["public.pem"], 35*60)
    log("[2/4] Generate independent transfer recipient key")
    publish = ROOT / "input-publish"
    publish.mkdir(exist_ok=True)
    keypair(ROOT/"trusted-private.pem", publish/"return-public.pem")
    log("[3/4] Download and authenticate source ISO")
    iso = get_source()
    log("[4/4] Encrypt input; no plaintext GitHub artifact")
    seal(iso, publish/"data.enc", folder/"public.pem", publish/"key.bin")
    iso.unlink()

def windows_key():
    if "GOOGLE_SERVICE_ACCOUNT_JSON" in os.environ:
        raise RuntimeError("Unexpected Drive credential in isolated job")
    keypair(ROOT/"windows-private.pem", ROOT/"key-publish"/"public.pem")

def validate_assets(archive):
    start = time.monotonic()
    with zipfile.ZipFile(archive) as z:
        if sorted(z.namelist()) != sorted(ASSETS):
            raise RuntimeError("Output must contain only two CPK data files")
        if sum(x.file_size for x in z.infolist()) > LIMIT:
            raise RuntimeError("Oversized asset archive")
        for name in sorted(ASSETS):
            info = z.getinfo(name)
            if info.file_size < 100*1024**2 or info.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError("Unexpected asset size or encoding")
            h = hashlib.sha256()
            with z.open(info) as f:
                header = f.read(4)
                if header != b"CPK ":
                    raise RuntimeError("Invalid CRI CPK header: " + name)
                h.update(header)
                done = 4
                for block in iter(lambda: f.read(CHUNK), b""):
                    h.update(block)
                    done += len(block)
                    progress("Verify " + name, done, info.file_size, start)
            log(f"Verified {name}: {info.file_size} bytes, SHA256 {h.hexdigest()}")

def windows_install():
    if "GOOGLE_SERVICE_ACCOUNT_JSON" in os.environ:
        raise RuntimeError("Unexpected Drive credential")
    log("[1/5] Receive encrypted source")
    folder, _ = artifact("ssss-input", ["data.enc", "key.bin", "return-public.pem"], 60*60)
    iso = ROOT/"source.iso"
    unseal(folder/"data.enc", iso, ROOT/"windows-private.pem", folder/"key.bin")
    if iso.stat().st_size != SOURCE_SIZE or digest(iso) != SOURCE_SHA:
        raise RuntimeError("Source verification failed")
    log("[2/5] Extract ISO using native Windows tooling")
    seven = shutil.which("7z") or r"C:\Program Files\7-Zip\7z.exe"
    media = ROOT/"media"
    media.mkdir(exist_ok=True)
    subprocess.run([seven, "x", str(iso), "-o"+str(media), "-y"], check=True, timeout=600)
    setup = media/"setup.exe"
    if not setup.is_file():
        raise RuntimeError("Installer missing")
    installed = ROOT/"installed"
    installed.mkdir(exist_ok=True)
    log("[3/5] Install to disposable Windows workspace (no game launch requested)")
    args = [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            "/SP-", "/NOICONS", "/TASKS=", "/DIR="+str(installed),
            "/LOG="+str(ROOT/"setup.log")]
    env = {k:v for k,v in os.environ.items() if k.upper() not in
           {"GH_TOKEN","GITHUB_TOKEN","ACTIONS_RUNTIME_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN",
            "ACTIONS_ID_TOKEN_REQUEST_URL","GOOGLE_SERVICE_ACCOUNT_JSON"}}
    result = subprocess.run(args, cwd=media, env=env, timeout=90*60)
    if result.returncode != 0:
        raise RuntimeError(f"Installer returned {result.returncode}")
    log("[4/5] Recover and validate CPK assets only")
    files = {}
    for p in installed.rglob("*"):
        if p.name.lower() in ASSETS and p.is_file():
            if p.name.lower() in files or not p.resolve().is_relative_to(installed.resolve()):
                raise RuntimeError("Ambiguous or unsafe asset path")
            files[p.name.lower()] = p
    if set(files) != ASSETS:
        raise RuntimeError("Required CPK files not recovered")
    archive = ROOT/"assets.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
        for name, path in sorted(files.items()):
            z.write(path, name)
    validate_assets(archive)
    log("[5/5] Encrypt data-only output; no executables, DLLs or installer exported")
    publish = ROOT/"output-publish"
    publish.mkdir(exist_ok=True)
    seal(archive, publish/"data.enc", folder/"return-public.pem", publish/"key.bin")

def receive():
    from googleapiclient.http import MediaFileUpload, MediaIoBaseUpload
    log("[1/4] Wait for isolated Windows output")
    folder, artifact_id = artifact("ssss-output", ["data.enc", "key.bin"], 155*60)
    archive = ROOT/"assets.zip"
    key = unseal(folder/"data.enc", archive, ROOT/"trusted-private.pem", folder/"key.bin")
    log("[2/4] Verify data-only archive and SHA-256")
    validate_assets(archive)
    sha = digest(archive)
    api = drive(False)
    m = api.files().get(fileId=DEST, fields="id,name,parents,trashed", supportsAllDrives=True).execute(num_retries=5)
    if (m.get("trashed") or DEST_PARENT not in m.get("parents", [])
            or m.get("name") not in {"SSSS-assets.pending","SSSS-transfer-key.json"}):
        raise RuntimeError("Destination placeholder changed; refusing overwrite")
    log("[3/4] Preserve private recovery descriptor before large upload")
    descriptor = json.dumps({"format":"AES-256-GCM nonce12 ciphertext tag16",
        "artifact_id":artifact_id,"run_id":RUN,"attempt":ATTEMPT,
        "key_b64":base64.b64encode(key).decode(),"zip_sha256":sha,
        "zip_size":archive.stat().st_size}, separators=(",",":")).encode()
    api.files().update(fileId=DEST, body={"name":"SSSS-transfer-key.json","mimeType":"application/json"},
        media_body=MediaIoBaseUpload(io.BytesIO(descriptor),mimetype="application/json",resumable=False),
        supportsAllDrives=True).execute(num_retries=5)
    log("[4/4] Upload verified archive into user-owned Drive destination")
    media = MediaFileUpload(str(archive), mimetype="application/zip", chunksize=CHUNK, resumable=True)
    req = api.files().update(fileId=DEST, body={"name":"SSSS-assets.zip","mimeType":"application/zip"},
        media_body=media, fields="id,name,size,sha256Checksum,parents", supportsAllDrives=True)
    start = time.monotonic()
    response = None
    while response is None:
        status, response = req.next_chunk(num_retries=5)
        if status:
            progress("Drive upload", status.resumable_progress, archive.stat().st_size, start)
    if (int(response["size"]) != archive.stat().st_size or
            response.get("sha256Checksum") not in (None, sha) or
            DEST_PARENT not in response.get("parents", [])):
        raise RuntimeError("Drive upload verification failed")
    log("DRIVE_ASSETS_OK SHA256 "+sha)

if __name__ == "__main__":
    {"prepare":prepare,"windows-key":windows_key,"windows-install":windows_install,
     "receive":receive}[sys.argv[1]]()
