#!/usr/bin/env python3
"""Run the same recompiled ARM64 entry on a macOS CI host before publishing.
The private iOS object archive remains unmodified. Only the temporary test
copy's Mach-O target metadata changes; no code bytes or guest bytes change.
No Steam authentication emulation. The test stops at completed CRT init.
"""
import os,pathlib,shutil,struct,mmap,subprocess,json,sys,platform
import integrate as I
def retarget(src,dst):
    shutil.copyfile(src,dst)
    count=0
    with dst.open("r+b") as f,mmap.mmap(f.fileno(),0) as m:
        if m[:8]!=b"!<arch>\n":raise RuntimeError("Not a static ar archive")
        pos=8
        while pos<len(m):
            if pos+60>len(m) or m[pos+58:pos+60]!=b"\x60\n":raise RuntimeError("Malformed ar header")
            name=m[pos:pos+16].decode("ascii").strip()
            size=int(m[pos+48:pos+58].decode("ascii").strip())
            start=pos+60;end=start+size
            if end>len(m):raise RuntimeError("Truncated member")
            obj=start+int(name[3:]) if name.startswith("#1/") else start
            if end-obj>=32 and struct.unpack_from("<I",m,obj)[0]==0xfeedfacf:
                _,cpu,sub,kind,ncmds,cmdsz,flags,res=struct.unpack_from("<8I",m,obj)
                if cpu!=0x0100000c or kind!=1 or obj+32+cmdsz>end:raise RuntimeError("Wrong archive architecture")
                cursor=obj+32;changed=False
                for _ in range(ncmds):
                    cmd,sz=struct.unpack_from("<2I",m,cursor)
                    if sz<8 or cursor+sz>obj+32+cmdsz:raise RuntimeError("Malformed Mach-O command")
                    if cmd==0x32:
                        if sz<24:raise RuntimeError("Malformed build version")
                        plat=struct.unpack_from("<I",m,cursor+8)[0]
                        if plat!=2:raise RuntimeError("Unexpected object platform "+str(plat))
                        struct.pack_into("<3I",m,cursor+8,1,0x000f0000,0x001a0000);changed=True
                    elif cmd==0x25:
                        struct.pack_into("<4I",m,cursor,0x24,sz,0x000f0000,0x001a0000);changed=True
                    cursor+=sz
                if not changed:raise RuntimeError("Missing platform metadata in ARM64 object")
                count+=1
                if count%2000==0:print(f"Smoke archive: retargeted {count} ARM64 object members",flush=True)
            pos=end+(size&1)
        m.flush()
    if count<100:raise RuntimeError("Insufficient archive members")
    I.run(["xcrun","ranlib",str(dst)])
    return count
def main():
    if platform.system()!="Darwin" or platform.machine()!="arm64":raise RuntimeError("Native Apple ARM64 runner required")
    R,K,O,HERE=I.R,I.K,I.O,I.HERE
    original=R/"libssss_aot.a";test=R/"libssss_aot_macos_smoke.a"
    if not original.is_file() or not (R/"native_registry.inc").is_file():raise RuntimeError("iOS link prerequisites missing")
    print("[1/3] Prepare independent macOS test archive; iOS code untouched",flush=True)
    count=retarget(original,test)
    # ios() already installed the native recomp_call and registry. This is a
    # distinct build tree, linked against the null graphics host for startup.
    I.cmake_append("SSSS_REAL_STARTUP_SMOKE",f'''
# SSSS_REAL_STARTUP_SMOKE
if(APPLE AND NOT IOS)
 add_executable(ssss_startup_smoke "{HERE/"smoke-main.cpp"}" "{HERE/"aot_bridge.c"}" "{HERE/"host_bridge.cpp"}")
 target_include_directories(ssss_startup_smoke PRIVATE "{HERE}" "{R}" "{K}")
 target_compile_definitions(ssss_startup_smoke PRIVATE SSSS_STARTUP_SMOKE=1)
 target_link_libraries(ssss_startup_smoke PRIVATE recomp_platform recomp_runtime recomp_dx_null "{test}")
 pop_link_gen(ssss_startup_smoke)
 set_target_properties(ssss_startup_smoke PROPERTIES RUNTIME_OUTPUT_DIRECTORY "{R}")
endif()
''')
    print("[2/3] Compile native diagnostic host",flush=True)
    build=R/"smoke-build"
    I.config("macos-stub",build)
    I.run(["cmake","--build",str(build),"--config","Release","--target","ssss_startup_smoke","--parallel","4"],cwd=K)
    print("[3/3] Execute real guest entry point with deadline, no authentication substitutions",flush=True)
    binary=R/"ssss_startup_smoke"
    log=O/"real-startup.log"
    result={"object_members":count,"native_arm64":True,"ios_archive_unchanged":True,"gameplay_verified":False,"steam_substituted":False,"crt_initializers_completed":False}
    try:
        with log.open("w") as f:
            p=subprocess.run([str(binary),str(I.EXE)],cwd=K,stdout=f,stderr=subprocess.STDOUT,timeout=90)
        result["exit_code"]=p.returncode
        s=log.read_text(errors="replace")
        result["crt_initializers_completed"]=p.returncode==0 and "SSSS_REAL_STARTUP_COMPLETE:" in s
        print(s[-18000:],flush=True)
    except subprocess.TimeoutExpired:
        result["timed_out"]=True
        print(log.read_text(errors="replace")[-18000:],flush=True)
    I.report("real-startup.json",result)
    if not result["crt_initializers_completed"]:raise RuntimeError("Real startup failed. IPA publication blocked; inspect real-startup.log.")
if __name__=="__main__":main()
