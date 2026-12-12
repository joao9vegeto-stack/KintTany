"""Content-keyed DLC fingerprint for verified Linux → macOS handoff.

Upstream intentionally keys local DLC by inode/ctime; those differ on a
new filesystem. Use the complete SHA-256 instead of bypassing validation.
"""
from pathlib import Path
import hashlib
def install(builder):
    orig=builder.dlc_inputs
    def portable(dlc_roms):
        result=[]
        for root in dlc_roms:
            p=Path(root)
            if p.is_file() and p.suffix.lower()==".img":
                with p.open("rb") as f: sha=hashlib.file_digest(f,"sha256").hexdigest()
                result.append(("requiem-dlc-content-v1",p.name,p.stat().st_size,sha))
            else:
                result.extend(orig([root]))
        return result
    builder.dlc_inputs=portable
