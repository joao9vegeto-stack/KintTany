"""Run the original executable with the actual Metal renderer, not null graphics.

The finite CI probe stops after three different non-black D3D9 readbacks.
No screenshots or original game content are uploaded. A passing result does
not prove the menu, gameplay, authentication, or iPhone presentation.
"""
import hashlib,json,os,re,subprocess,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"ssss-host"))
import integrate as I
def main():
    R,K,O,HERE=I.R,I.K,I.O,I.HERE
    lib=R/"libssss_aot.a";test=R/"libssss_aot_macos_smoke.a"
    old=json.loads((O/"real-startup.json").read_text())
    with lib.open("rb") as f:sha=hashlib.file_digest(f,"sha256").hexdigest()
    assert sha==old["ios_archive_sha256"] and test.is_file(),"Archive verification mismatch"
    I.cmake_append("SSSS_OFFSCREEN_FIRST_FRAME",f"""
# SSSS_OFFSCREEN_FIRST_FRAME
if(APPLE AND NOT IOS AND TARGET pop_smoke)
 target_sources(pop_smoke PRIVATE "{HERE/'aot_bridge.c'}" "{HERE/'host_bridge.cpp'}" "{R.parent/'ssss-jump-check'/'candidate.c'}" "{HERE.parent/'ssss-jumps'/'checkpoint.c'}")
 target_include_directories(pop_smoke PRIVATE "{HERE}" "{R}" "{K}" "{HERE.parent/'ssss-jumps'}")
 target_compile_definitions(pop_smoke PRIVATE SSSS_VC10_SCOPED=1 SSSS_PORT_SCHED_POLL=1)
 target_link_libraries(pop_smoke PRIVATE "{test}")
 set_target_properties(pop_smoke PROPERTIES RUNTIME_OUTPUT_DIRECTORY "{R}")
endif()
""")
    build=R/"smoke-build"
    I.config("macos-stub",build)
    I.run(["cmake","--build",str(build),"--config","Release","--target","pop_smoke","--parallel","4"],cwd=K)
    binary=R/"pop_smoke";assert binary.is_file(),str(binary)
    script=R/"first-frame.script";script.write_text("# No input: observe the original boot sequence.\n")
    env=dict(os.environ,RECOMP_EXE=str(I.EXE),RECOMP_SSSS_FIRST_FRAME="1",
             RECOMP_CS="0",RECOMP_NO_MODS="1",RECOMP_SMOKE_SECONDS="180",
             RECOMP_SMOKE_DRAWABLE="1280x720",SDL_AUDIODRIVER="dummy")
    log=O/"first-frame-metal.log"
    started=time.monotonic();frames=[];seen=set();fatal=None;exit_code=None
    rx=re.compile(r"SSSS_REAL_METAL_FRAME frame=(\d+) width=(\d+) height=(\d+) lit=(\d+) pixels=(\d+) hash=([0-9a-f]{16})")
    bad=re.compile(r"IMPORT_NOT_READY|IMPORT_DISPATCH_FAILED|GUEST_MEMORY_FAULT|UNRESOLVED_NATIVE_TARGET|UNRESOLVED_ENTRY|SSSS_BRIDGE_FAULT|not translated:|shader failed to compile:|smoke: no GPU device|SSSS_LOCAL_SHUTDOWN:")
    with log.open("w") as out,log.open() as inp:
        proc=subprocess.Popen([str(binary),"--script",str(script)],cwd=K,env=env,stdout=out,stderr=subprocess.STDOUT)
        try:
            while time.monotonic()-started<180:
                while (line:=inp.readline()):
                    if bad.search(line):fatal=line.strip()
                    m=rx.search(line)
                    if m:
                        n,w,h,lit,pixels=map(int,m.groups()[:5]);sig=m.group(6)
                        if pixels==w*h and lit>=max(1,pixels//1000) and sig not in seen:
                            seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))
                if fatal or len(frames)>=3 or proc.poll() is not None:break
                if int(time.monotonic()-started)%10==0:
                    print(f"Real Metal probe: {time.monotonic()-started:.0f}s / 180s; distinct nonblack D3D9 readbacks {len(frames)}/3",flush=True)
                time.sleep(1)
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:proc.wait(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
            exit_code=proc.returncode
    full=log.read_text(errors="replace")
    if (match:=bad.search(full)) and not fatal:fatal=match.group(0)
    ok=len(frames)>=3 and not fatal and "GPU backend: metal" in full
    result=dict(changing_nonblack_d3d9_frames_verified=ok,distinct_frames=frames,
                fatal=fatal,exit_code=exit_code,elapsed_seconds=round(time.monotonic()-started,1),
                ios_archive_sha256=sha,menu_verified=False,gameplay_verified=False,
                authorized_platform_provider=False,real_metal="GPU backend: metal" in full)
    (O/"first-frame.json").write_text(json.dumps(result,indent=2))
    print(full[-20000:],flush=True)
    print("SSSS_FIRST_FRAME_RESULT",json.dumps(result),flush=True)
    if not ok:raise SystemExit("No verified changing Metal frames; do not publish another frozen IPA")
if __name__=="__main__":main()
