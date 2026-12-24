"""Exact anchors for the pinned Prag2iOS host; no shader-chain or guest ABI changes."""
import json
from pathlib import Path

def apply(engine, once):
    p=engine/"dm/gfx/nvn/nvn_mtl.m"
    text=p.read_text()
    hunks=json.loads(Path(__file__).with_name("dec23_backports.json").read_text())
    for a,b in hunks:
        text=once(text,a,b)
    p.write_text(text)
    print(f"[prag-dec23] {len(hunks)} exact host anchors applied",flush=True)
