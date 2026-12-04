"""Generate verified RomFS identity without modifying game data."""
import hashlib, json
from pathlib import Path

def sha256(path):
    h=hashlib.sha256()
    with open(path,"rb") as inp:
        for chunk in iter(lambda:inp.read(8<<20),b""): h.update(chunk)
    return h.hexdigest()

def ensure_identity(directory,title,version):
    import romfs_image as ri
    image=Path(directory)/"RomFS.img"
    meta={"title":title.lower(),"version":version,"bytes":image.stat().st_size,
          "sha256":sha256(image),"identity":ri.identity(str(image),title,version)}
    image.with_name("RomFS.img.id").write_text(json.dumps(meta,indent=2)+"\n")
    return meta
