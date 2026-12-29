#!/usr/bin/env python3
"""One deterministic patch chain for both portable and native hosts."""
import argparse,pathlib,subprocess,sys,py_compile
ROOT=pathlib.Path(__file__).resolve().parent.parent
STEPS=("launcher/prepare.py","ssss-next/prepare.py","ssss-host/diagnostics.py",
       "ssss-host/startup.py","ssss-host/crt10.py","ssss-host/stl10.py",
       "ssss-host/runtime15.py","ssss-streams/prepare.py","ssss-deps/prepare.py",
       "ssss-graphics/prepare.py","ssss-complete/prepare.py","ssss-local-runtime/prepare.py",
       "ssss-host/prepare-family.py","ssss-host/prepare-render-crt.py","ssss-host/prepare-win32-rtti.py","ssss-host/prepare-local-cpp.py")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);a=p.parse_args()
    for s in STEPS:py_compile.compile(str(ROOT/s),doraise=True)
    for i,s in enumerate(STEPS,1):
        print(f"[{i}/{len(STEPS)} | {100*(i-1)/len(STEPS):.0f}%] {s}",flush=True)
        subprocess.run([sys.executable,"-u",str(ROOT/s),"--kit",str(a.kit)],check=True,cwd=ROOT)
    print("[100%] Consolidated patch chain applied",flush=True)
