"""Compile full prepared Metal backend with actual CMake target and Apple SDK.
Before CPK download and AOT recovery; no substitute or synthetic Metal headers.
Reuses the smoke-build directory, which the later probe configures again
with the native archive and bridge. No attempt to link or execute here.
"""
from pathlib import Path
import subprocess,sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"ssss-host"))
import integrate as I

def main():
    I.run(["c++","-std=c++17","-O2",str(Path(__file__).resolve().parent/"navigation-replay-test.cpp"),"-o",str(I.R/"navigation-replay-test")],cwd=I.K)
    I.run([str(I.R/"navigation-replay-test")],cwd=I.K)
    here=Path(__file__).resolve().parent;metal=I.K/"host/gpu/metal"
    # Generated pictures and HDR: timing, the shader on the CPU, then on this Mac's GPU,
    # and the phone-only display path through the real iOS SDK.
    I.run(["c++","-std=c++17","-O2",str(here/"frame-output-clock-test.cpp"),"-o",str(I.R/"frame-clock-test")],cwd=I.K)
    I.run([str(I.R/"frame-clock-test")],cwd=I.K)
    body=I.R/"frame-output-test";body.mkdir(parents=True,exist_ok=True)
    (body/"frame-output-body.inc").write_text("".join(l for l in (here/"frame-output.metal").read_text().splitlines(True)
        if not l.startswith(("#include <metal_stdlib>","using namespace metal"))))
    I.run(["xcrun","clang++","-std=c++20","-O2","-w","-I"+str(body),str(here/"frame-output-test.cpp"),"-o",str(body/"test")],cwd=I.K)
    I.run([str(body/"test")],cwd=I.K)
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    I.run(["xcrun","--sdk","iphoneos","clang++","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=c++20","-fobjc-arc","-O2","-Wall",
           "-c",str(metal/"frame_output.mm"),"-o",str(body/"ios.o")],cwd=I.K)
    I.run(["xcrun","--sdk","macosx","clang++","-std=c++20","-fobjc-arc","-O2","-I"+str(metal),str(here/"frame-output-metal-test.mm"),str(metal/"frame_output.mm"),
           "-framework","Foundation","-framework","Metal","-framework","QuartzCore","-o",str(body/"metal")],cwd=I.K)
    I.run([str(body/"metal"),str(here.parent/"launcher/cosmos.metal")],cwd=I.K)
    # What only the phone's SDK compiles: CoreText in the counters and the launcher.
    for source in ("host/performance_overlay.cpp","host/launcher/launcher_ui.cpp","host/gpu/metal/metal_device.mm"):
        I.run(["xcrun","--sdk","iphoneos","clang++","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=c++20","-fobjc-arc","-fsyntax-only",
               "-I"+str(I.K),"-I"+str(I.K/"runtime"),"-I"+str(I.K/"third_party"),"-I"+str(I.K/"host"),str(I.K/source)],cwd=I.K)
    dx=[str(I.K/"dx"/f) for f in ("d3d9_shader.cpp","d3d9_shadergen.cpp")]
    I.run(["c++","-std=c++17","-O2","-I"+str(I.K),str(here/"full-cover-test.cpp"),*dx,"-o",str(body/"cover")],cwd=I.K)
    I.run([str(body/"cover")],cwd=I.K)
    # The whole Direct3D renderer on this Mac's GPU, then again under Metal's own validation.
    I.run(["xcrun","--sdk","macosx","clang++","-std=c++20","-fobjc-arc","-O2","-w","-I"+str(I.K),"-I"+str(I.K/"host"),"-I"+str(I.K/"runtime"),"-I"+str(metal),
           str(here/"gpu-cost-test.mm"),str(metal/"d3d9_metal.mm"),str(metal/"metal_device.mm"),str(metal/"frame_output.mm"),str(I.K/"host/gpu/d3d9_warm.cpp"),*dx,str(I.K/"platform/os_posix.cpp"),str(I.K/"platform/env.cpp"),
           "-framework","Foundation","-framework","Metal","-framework","QuartzCore","-framework","CoreVideo","-o",str(body/"renderer")],cwd=I.K)
    kept=body/"effects";known=kept/"d3d9-warm.txt"
    I.run(["env","RECOMP_EFFECTS_DIR="+str(kept),str(body/"renderer")],cwd=body)
    I.run(["env","MTL_DEBUG_LAYER=1","RECOMP_EFFECTS_LATE=1","RECOMP_EFFECTS_DIR="+str(body/"late"),str(body/"renderer")],cwd=body)
    # What one run combined, the next one must know before it draws, and learn nothing new.
    first=known.read_text()
    if first.count("\nP1 ")<5:raise RuntimeError("Effect combinations were not kept")
    I.run(["env","MTL_DEBUG_LAYER=1","RECOMP_EFFECTS_DIR="+str(kept),str(body/"renderer")],cwd=body)
    if known.read_text()!=first:raise RuntimeError("The same pictures needed new combinations")
    print("[1/3] Generate actual game configuration",flush=True)
    I.setup()
    build=I.R/"smoke-build"
    print("[2/3] Configure actual macOS Metal smoke target",flush=True)
    I.config("macos-stub",build)
    # The native screens, through the iOS SDK now rather than after the long probe.
    config=next(build.rglob("game_config.h"));sdl=next(build.rglob("SDL3/SDL.h"))
    I.run(["xcrun","--sdk","iphoneos","clang++","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=c++20","-fobjc-arc","-fsyntax-only","-w",
           "-I"+str(config.parent),"-I"+str(sdl.parent.parent),"-I"+str(I.K),"-I"+str(I.K/"host"),"-I"+str(I.K/"runtime"),"-I"+str(I.K/"third_party"),
           str(I.K/"host/sdl/platform_ui_ios.mm")],cwd=I.K)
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
