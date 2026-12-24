"""Preserve sparse residency, optimize exact-key lookups and host FG median."""
import itertools, json, re
from pathlib import Path
def apply(engine,once):
    items=json.loads(Path(__file__).with_name("perf54_hunks.json").read_text())
    for path,a,b in items:
        p=engine/path
        p.write_text(once(p.read_text(),a,b))
    text=(engine/"dm/gfx/msl/fgwarp.metal").read_text()
    pairs=[tuple(map(int,p)) for p in re.findall(r"p54_swap\(a\[(\d+)\],a\[(\d+)\]\);",text)]
    assert len(pairs)==19
    for perm in itertools.permutations(range(9)):
        a=list(perm)
        for i,j in pairs:
            if a[i]>a[j]:a[i],a[j]=a[j],a[i]
        assert a[4]==4
    print("[prag54] median network all 362880 permutations passed",flush=True)
