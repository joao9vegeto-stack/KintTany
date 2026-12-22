import json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
TARGET=os.environ.get("ROGUE_TARGET","rogue")
if TARGET not in ("rogue","blackflag"): raise RuntimeError("Invalid target: "+TARGET)
C=json.loads((ROOT/"targets"/(TARGET+".json")).read_text())
HANDOFF=ROOT/("handoff-"+TARGET+".json")
def standalone_profile(engine):
    # Program 0 must not implicitly pack program 1. Keep the registered modules,
    # shader settings and build IDs exactly as upstream.
    p=Path(engine)/"dm/games/010044700DEB0000/game.tsv"
    text=p.read_text()
    line="programs\t1=010044700DEB0001\n"
    if text.count(line)==1: p.write_text(text.replace(line,"",1))
    elif any(x.startswith("programs\t") for x in text.splitlines()): raise RuntimeError("Unexpected upstream program list")
