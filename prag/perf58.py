"""Quiet normal gameplay; keep residency feedback and ordinary frame timing.
SDR display-referred midtone compensation, not a game-lighting fix.
"""
import json
from pathlib import Path
def apply(engine,once):
    for path,a,b in json.loads(Path(__file__).with_name("perf58_hunks.json").read_text()):
        p=engine/path
        p.write_text(once(p.read_text(),a,b))
    s=(engine/"dm/gfx/nvn/nvn_mtl.m").read_text()
    for marker in ("p48_complete(p);","if (trace || kind==9)","if (kind==9) p[63]=nr;","return pv_forensic() && f && f%48u<2;"):
        assert marker in s,marker
    assert "e=(f && atoi(f)) ? \"every:121\" : \"-1\";" in s
    shader=(engine/"dm/gfx/msl/present.metal").read_text()
    assert "return x+k*x*(1.0f-x);" in shader
    # Verify endpoints, no clipping or nonmonotonicity, and identity.
    for k in (0.0,0.25,0.5):
        prev=-1.0
        for i in range(65537):
            x=i/65536
            y=x+k*x*(1-x)
            assert x<=y<=1.0 and y>=prev
            if k==0:assert y==x
            prev=y
        assert prev==1.0
    print("[prag58] quiet profiling defaults, residency invariants and 196611 SDR curve samples PASS",flush=True)
