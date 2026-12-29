"""Replace only the generic smoke executable's foreign-game driver."""
from pathlib import Path
import argparse,shutil
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Dedicated Metal seam changed: "+a[:100])
    return s.replace(a,b,1)
def kit(k):
    p=k/"host/CMakeLists.txt";s=p.read_text()
    a='''    SOURCES \${HOST}/smoke_main.cpp \${HOST}/script.cpp \${HOST}/input.cpp \${HOST}/input_gate.cpp
            \${HOST}/input_touch.cpp \${HOST}/controls/vpad_host_api.cpp \${HOST}/sdl/keymap.cpp
            \${HOST}/page_overlay.cpp \${POP_PRESENT_SOURCES} \${HOST}/audio_math.cpp'''
    b='''    SOURCES \${HOST}/ssss_metal_main.cpp \${HOST}/input.cpp \${HOST}/input_gate.cpp
            \${HOST}/input_touch.cpp \${HOST}/controls/vpad_host_api.cpp \${HOST}/sdl/keymap.cpp
            \${HOST}/page_overlay.cpp \${POP_PRESENT_SOURCES} \${POP_AUDIO_SOURCES}'''
    a=a.replace("\\$","$");b=b.replace("\\$","$")
    s=rep(s,a,b)
    # Do not depend on the upstream game's script probe, if one is provided.
    s=rep(s,"  if(TARGET smoke_probe)\n    add_dependencies(pop_smoke smoke_probe)\n  endif()","  # Dedicated SSSS Metal host has no game-specific smoke-probe dependency.")
    p.write_text(s)
    shutil.copyfile(H/"main.cpp",k/"host/ssss_metal_main.cpp")
    block=s[s.index("  pop_host(pop_smoke GEN UI_LAYER"):s.index("  pop_link_sdl(pop_smoke)")]
    if "smoke_main.cpp" in block or "/script.cpp" in block or "ssss_metal_main.cpp" not in block:
        raise RuntimeError("Foreign game sources still linked")
    print("SSSS_DEDICATED_METAL_TARGET_READY",flush=True)
def probe():
    p=ROOT/"ssss-first-frame/probe.py";s=p.read_text()
    s=rep(s,'    script=R/"first-frame.script";script.write_text("# No input: observe the original boot sequence.\\n")\n','')
    s=rep(s,'RECOMP_EXE=str(I.EXE),RECOMP_SSSS_FIRST_FRAME="1",','RECOMP_EXE=str(I.EXE),RECOMP_GPU_BACKEND="metal",RECOMP_SSSS_FIRST_FRAME="1",')
    s=rep(s,'[str(binary),"--script",str(script)]','[str(binary),str(I.EXE)]')
    s=rep(s,'hold_started=None;alive_after_frame_hold=False','hold_started=None;alive_after_frame_hold=False;hold_frame=0;late_frame=False')
    s=rep(s,'seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))','seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))\n                            if hold_started is not None and time.monotonic()-hold_started>=5 and n>hold_frame:late_frame=True')
    s=rep(s,'if hold_started is None:hold_started=time.monotonic()\n                    elif time.monotonic()-hold_started>=5 and len(frames)>=4:','if hold_started is None:hold_started=time.monotonic();hold_frame=frames[-1]["frame"]\n                    elif late_frame and len(frames)>=4:')
    s=rep(s,'|smoke: no renderer")','|smoke: no renderer|SSSS_DEDICATED_LOAD_FAILED|SSSS_DEDICATED_AUDIO_INIT_FAILED|SSSS_DEDICATED_WORKERS_OUTLIVED_SHUTDOWN")')
    s=rep(s,'and "GPU backend: metal" in full','and "GPU backend: metal" in full and "SSSS_DEDICATED_METAL_HOST:" in full')
    p.write_text(s);compile(s,str(p),"exec")
    # Print proper separate trace lines, not literal backslash-n sequences.
    for name in ("aot_bridge.c","host_bridge.cpp"):
        p=ROOT/"ssss-host"/name;s=p.read_text()
        lines=s.splitlines(keepends=True)
        for i,line in enumerate(lines):
            if any(x in line for x in ("SSSS_NATIVE_FAULT_TRACE","SSSS_FAULT_DISPATCH","SSSS_NATIVE_BACKTRACE","GUEST_MEMORY_FAULT")):
                lines[i]=line.replace(r"\\n",r"\n")
        p.write_text("".join(lines))
    print("SSSS_DEDICATED_METAL_PROBE_READY",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--probe",action="store_true");a=p.parse_args()
    if a.kit:kit(a.kit)
    elif a.probe:probe()
    else:p.error("Specify --kit or --probe")
