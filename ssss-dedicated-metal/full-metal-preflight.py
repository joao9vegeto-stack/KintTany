"""Compile full prepared Metal backend with actual CMake target and Apple SDK.
Before CPK download and AOT recovery; no substitute or synthetic Metal headers.
Reuses the smoke-build directory, which the later probe configures again
with the native archive and bridge. No attempt to link or execute here.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"ssss-host"))
import integrate as I

def main():
    I.run(["c++","-std=c++17","-O2",str(Path(__file__).resolve().parent/"navigation-replay-test.cpp"),"-o",str(I.R/"navigation-replay-test")],cwd=I.K)
    I.run([str(I.R/"navigation-replay-test")],cwd=I.K)
    print("[1/3] Generate actual game configuration",flush=True)
    I.setup()
    build=I.R/"smoke-build"
    print("[2/3] Configure actual macOS Metal smoke target",flush=True)
    I.config("macos-stub",build)
    print("[3/3] Compile complete Metal backend and dedicated host translation units",flush=True)
    I.run(["cmake","--build",str(build),"--config","Release","--target",
           "host/CMakeFiles/pop_smoke.dir/gpu/metal/d3d9_metal.mm.o",
           "host/CMakeFiles/pop_smoke.dir/ssss_metal_main.cpp.o",
           "--parallel","4"],cwd=I.K)
    print("SSSS_FULL_METAL_TRANSLATION_UNIT_PREFLIGHT_OK",flush=True)
    depth_test=Path(__file__).resolve().parent/"shared-depth-test.mm"
    I.run(["xcrun","--sdk","macosx","clang++","-std=c++17","-fobjc-arc","-O2",
           str(depth_test),"-framework","Foundation","-framework","Metal","-o",str(I.R/"shared-depth-test")],cwd=I.K)
    I.run([str(I.R/"shared-depth-test")],cwd=I.K)
if __name__=="__main__":main()
