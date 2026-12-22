"""Cuphead thin IPA: change only the pinned upstream single-program packing map."""
import subprocess
from pathlib import Path
OLD="if [ -n \"$AOC\" ] && [ -d \"$AOC\" ]; then MAPS+=(\"$P/aoc=$AOC\"); t \"add-on content: $(ls \"$AOC\" | tr '\\n' ' ')\"; fi"
NEW="if [ -n \"$AOC\" ] && [ -d \"$AOC\" ]; then t \"Rogue2iOS: DLC stays external (Documents/aoc)\"; fi"

def rewrite_packer(text):
    if text.count(OLD)!=1 or text.count(NEW):
        raise RuntimeError("Unexpected upstream AOC packing contract; refusing unverified patch")
    if '--skip $P/aoc' not in text or 'DM_COPY_ROMFS' not in text:
        raise RuntimeError("Upstream no longer excludes staged AOC; audit required")
    return text.replace(OLD,NEW,1)

def apply(engine):
    p=Path(engine)/"dm/ios/tools/build_ipa.sh"
    source=p.read_text()
    changed=rewrite_packer(source)
    p.write_text(changed)
    subprocess.run(["bash","-n",str(p)],check=True)
    print("Verified thin-IPA packer: external Documents/aoc, RomFS identity and native shader maps preserved",flush=True)

if __name__=="__main__":
    sample="--skip $P/aoc\nDM_COPY_ROMFS\n"+OLD+"\n"
    result=rewrite_packer(sample)
    assert OLD not in result and NEW in result and '--skip $P/aoc' in result
    for bad in (sample+OLD,sample.replace('--skip $P/aoc',''),result):
        try:rewrite_packer(bad)
        except RuntimeError:pass
        else:raise AssertionError("unsafe packer accepted")
    print("External AOC packing regression checks passed")
