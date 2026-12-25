"""Run all portable source transformations and CPU tests before using scarce Mac runner."""
import subprocess, sys, tempfile
from pathlib import Path
import perf_relink as r
import prag_visibility, quality_neon, perf52, perf53, perf54, perf55, perf56, perf58, perf60, perf62, perf65, perf67, test_mesh_stream
def main():
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)
        print("[1/4] Fetch pinned host",flush=True)
        subprocess.run(["git","init","-q",str(p)],check=True)
        subprocess.run(["git","-C",str(p),"fetch","--depth","1","https://github.com/seedds/nxnative.git",r.PIN],check=True)
        subprocess.run(["git","-C",str(p),"checkout","--detach","FETCH_HEAD"],check=True)
        assert subprocess.check_output(["git","-C",str(p),"rev-parse","HEAD"],text=True).strip()==r.PIN
        print("[2/4] Apply exact Build 49/51/52 native patches",flush=True)
        r.patch_runtime(p,"preflight")
        prag_visibility.patch_native(p,r.once)
        print("[3/4] Run portable differential and residency tests",flush=True)
        quality_neon.apply(p,r.once);perf52.apply(p,r.once);perf53.apply(p,r.once);perf54.apply(p,r.once);perf55.apply(p,r.once);perf56.apply(p,r.once);perf58.apply(p,r.once);perf60.apply(p,r.once);perf62.apply(p,r.once);perf65.apply(p,r.once);perf67.apply(p,r.once)
        test_mesh_stream.run(p/"dm/gfx/nvn/nvn_mtl.m")
        print("[4/4] Portable preflight PASS. Metal and ARM64 NEON remain Mac/device checks.",flush=True)
if __name__=="__main__":main()
