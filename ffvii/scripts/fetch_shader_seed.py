"""Fetch the exact proven run #2, never fall back to shader compilation."""
import hashlib, json, os, sys, time, zipfile
from pathlib import Path
import requests

ARTIFACT = 16405988507
RUN = 48534779972
COMMIT = "1a1735bd608d2cf0d32bfe1d0d5645b52be330f1"
SIZE = 1204494212
DIGEST = "6e8ae5ac75d5a99be3cc2ca3f2477381943b49b2e0b543cefd8fc792f57dbd64"
CHUNK = 64 << 20
URL = f"https://api.github.com/repos/joao9vegeto-stack/KintTany/actions/artifacts/{ARTIFACT}"
NAME = "FF2iOS-CrisisCoreFFVII.ipa"

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def main(root):
    root.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"], "Accept":"application/vnd.github+json"}
    meta = requests.get(URL, headers=headers, timeout=60)
    meta.raise_for_status()
    m = meta.json()
    if (m["id"] != ARTIFACT or m["expired"] or m["size_in_bytes"] != SIZE
            or m["digest"] != "sha256:" + DIGEST or m["workflow_run"]["id"] != RUN
            or m["workflow_run"]["head_sha"] != COMMIT):
        raise RuntimeError("Wrong or expired source artifact")
    path = root / "artifact.zip"
    partial = path.with_suffix(".part")
    if not path.is_file() or path.stat().st_size != SIZE or digest(path) != DIGEST:
        done = min(partial.stat().st_size, SIZE) if partial.is_file() else 0
        done = (done // CHUNK) * CHUNK
        with partial.open("a+b") as f: f.truncate(done)
        while done < SIZE:
            end = min(done + CHUNK, SIZE) - 1
            for attempt in range(5):
                try:
                    red = requests.get(URL + "/zip", headers=headers, allow_redirects=False, timeout=60)
                    red.raise_for_status()
                    with requests.get(red.headers["Location"], headers={"Range":f"bytes={done}-{end}","Accept-Encoding":"identity"}, stream=True, timeout=(30,180)) as response:
                        if response.status_code != 206 or response.headers.get("Content-Range") != f"bytes {done}-{end}/{SIZE}":
                            raise RuntimeError("Invalid 64 MiB HTTP range")
                        with partial.open("ab") as f:
                            for chunk in response.iter_content(1 << 20): f.write(chunk)
                    if partial.stat().st_size != end + 1: raise RuntimeError("Truncated range")
                    break
                except Exception:
                    with partial.open("r+b") as f: f.truncate(done)
                    if attempt == 4: raise
                    time.sleep(2**attempt)
            done = end + 1
            print(f"[FF2iOS] Seed artifact {done/SIZE:.1%} ({done/(1<<20):.1f} MiB), 64 MiB ranges", flush=True)
        if digest(partial) != DIGEST:
            partial.unlink()
            raise RuntimeError("Seed artifact SHA-256 mismatch")
        partial.replace(path)
    with zipfile.ZipFile(path) as z:
        for name in (NAME, "build-report.json"):
            matches = [n for n in z.namelist() if Path(n).name == name and not n.endswith("/")]
            if len(matches) != 1: raise RuntimeError(f"Ambiguous seed member {name}")
            with z.open(matches[0]) as src, (root/name).open("wb") as dst:
                while block := src.read(8 << 20): dst.write(block)
    report = json.loads((root/"build-report.json").read_text())
    if report["github_sha"] != COMMIT or str(report["run_id"]) != str(RUN) or digest(root/NAME) != report["ipa_sha256"]:
        raise RuntimeError("Seed IPA provenance/integrity mismatch")
    print(f"[FF2iOS] Proven seed IPA run {RUN}, commit {COMMIT}, SHA-256 verified", flush=True)
if __name__ == "__main__":
    main(Path(sys.argv[1]))
