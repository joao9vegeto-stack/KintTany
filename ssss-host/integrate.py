"""Private native host integration. Link and audit only: no guest execution."""
import collections,json,os,pathlib,re,shutil,subprocess,sys,zipfile,platform,tomllib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"ssss-port"))
import inspect_pe as prior
import pefile
HERE=pathlib.Path(__file__).resolve().parent
R=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-host";R.mkdir(exist_ok=True)
K=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-kit"
O=pathlib.Path("build-ssss-host");O.mkdir(exist_ok=True)
G=R/"game";(G/"original").mkdir(parents=True,exist_ok=True)
EXE=G/"original/SSSS.exe"
CFG=("136q81FsiwtGDxWkRGEZfw4EMMQpNO13j",675342347,"e5d62d49ae2289401033f650e3e7c5d326ef0fec8f0dcd14f8993d1cc279a206")
def run(args,**kw):return subprocess.run(args,check=True,**kw)
def report(name,value):
    (O/name).write_text(json.dumps(value,indent=2))
    print(name,json.dumps(value),flush=True)
def fetch():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    secret=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    cred=service_account.Credentials.from_service_account_info(secret,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    prior.get(api,prior.EXE,EXE)
    if not os.environ.get("SSSS_SOURCE_ONLY"):prior.get(api,CFG,R/"cfg.zip")
def setup():
    pe=pefile.PE(str(EXE))
    if pe.FILE_HEADER.Machine!=0x14c:raise RuntimeError("Wrong PE architecture")
    base=pe.OPTIONAL_HEADER.ImageBase;ep=base+pe.OPTIONAL_HEADER.AddressOfEntryPoint
    heap=(base+pe.OPTIONAL_HEADER.SizeOfImage+0x10ffff)&~0xffff
    (G/"game.toml").write_text(f'''[game]
id = "ssss"
name = "Saint Seiya Soldiers Soul"
app_name = "SSSS2iOS"
bundle_id = "dev.ssss2ios.native"
executable = "SSSS.exe"
sha256 = "{prior.EXE[2]}"
image_base = {base}
entry_point = {ep}
heap_base = {heap}
guest_size = 536870912
guest_root = 'C:\\SSSS'
developer_exe = "original/SSSS.exe"
windows_version = "6.1"
[controls]
default_layout = "pad"
pad = "native"
[controls.native]
# The PC manual describes an Xbox 360 controller. Expose one logical
# XInput controller, not a second generic PS-ordered DirectInput joystick.
# DirectInput keyboard and mouse remain registered.
xinput = true
dinput = false
attached_only = false
[mods]
builtin = "none"
[translate]
globals = "globals.toml"
[hooks]
frame_clock_begin = 0
frame_clock_wait = 0
frame_clock_wait_clamp = 0
frame_clock_clamp_deadline = 0
frame_clock_wait_deadline = 0
cursor_surface_ptrs = []
mouse_vtable = 0
mouse_device_ptr = 0
mouse_device_right = 0
camera = 0
''')
    # Required by the pinned configuration generator. Do not import unrelated
    # Populous addresses or invent game-specific hooks.
    (G/"globals.toml").write_text("# No verified game-specific globals yet.\n[globals]\n",encoding="utf-8")
    run([sys.executable,str(K/"tools/gen_game_config.py"),"--game-dir",str(G),
         "--header",str(R/"preflight/game_config.h"),"--cmake",str(R/"preflight/game_config.cmake")],cwd=K)
    # The pinned kit still compiles Populous-only pacing even when its mods are disabled.
    # Remove the entire address-dependent implementation for this unrelated game.
    kernel=K/"runtime/kernel32.cpp"
    source=kernel.read_text()
    marker="static uint32_t native_frame_clock(X86 *c) {"
    replacement="static uint32_t native_frame_clock(X86 *c) { (void)c; return 0; }\n"
    if replacement not in source:
        if source.count(marker)!=1:raise RuntimeError("Native pacing seam changed")
        start=source.index(marker);end=source.index("\nvoid k_GetTickCount(X86 *c)",start)
        kernel.write_text(source[:start]+replacement+source[end:])
    # Check every stub-config hook has a definition in this config; no foreign VA is copied.
    stub=tomllib.loads((K/"games/stub/game.toml").read_text())
    conf=tomllib.loads((G/"game.toml").read_text())
    missing=set(stub.get("hooks",{}))-set(conf.get("hooks",{}))
    if missing:raise RuntimeError("Missing disabled hooks: "+str(sorted(missing)))
    print("GAME_CONFIG_PREFLIGHT_OK",flush=True)
    slots=[(i.address,d.dll.decode("ascii").lower(),i.name.decode("ascii") if i.name else "ord"+str(i.ordinal)) for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports]
    with (R/"actual_imports.inc").open("w") as f:
        f.write("struct Actual{uint32_t iat;const char*dll,*name;};\nstatic const Actual actual_imports[]={\n")
        for a,d,n in slots:f.write(f"{{0x{a:x}u,{json.dumps(d)},{json.dumps(n)}}},\n")
        f.write("};\n")
    pe.close()
    p=K/"runtime/imports.cpp";s=p.read_text()
    if "SSSS_STRICT_CLASSIFIER" not in s:
        # Preserve distinction between explicit runtime COM methods and guessed CRT fallbacks.
        for old,new in [("uint32_t calls = 0;","uint32_t calls = 0;\n    bool ssss_explicit_handler = false;"),
                        ("t.fn = fn;\n            t.argc = argc_stdcall;","t.fn = fn;\n            t.ssss_explicit_handler = true;\n            t.argc = argc_stdcall;"),
                        ("t.fn = fn;\n    t.argc = argc_stdcall;","t.fn = fn;\n    t.ssss_explicit_handler = fn != nullptr;\n    t.argc = argc_stdcall;"),
                        ("    crt_register();","    crt_register();\n    extern void ssss_crt_compat_init();\n    ssss_crt_compat_init();")]:
            if s.count(old)!=1:raise RuntimeError("Pinned import seam changed: "+old)
            s=s.replace(old,new)
        p.write_text(s+r'''
// SSSS_STRICT_CLASSIFIER: registered exact handlers, not guessed fallback semantics.
extern "C" int ssss_import_class(uint32_t a){
    if(!imports_is_trampoline(a))return 0;
    uint32_t i=(a-TRAMP_BASE)/TRAMP_STRIDE;
    if(i>=tramps().size())return 0;
    const Tramp&t=tramps()[i];
    if(lower_dll(t.dll.c_str())=="steam_api.dll"||!t.fn)return 0;
    auto it=registry().find(key_of(t.dll.c_str(),t.name.c_str()));
    return t.argc!=ARGC_UNKNOWN&&(t.ssss_explicit_handler||(it!=registry().end()&&it->second.fn==t.fn))?1:2;
}
'''+(HERE/"compat.inc").read_text()+'\nvoid ssss_crt_compat_init(){ssss_register_crt_compat();}\n')
    dx=K/"dx/dx.cpp";d=dx.read_text()
    if "SSSS_DX_COMPAT" not in d:
        anchor="void dx_register_shims() {"
        if d.count(anchor)!=1 or d.count("    xinput_register();")!=1:raise RuntimeError("Pinned DX seam changed")
        d=d.replace(anchor,'extern "C" void ssss_register_dx_compat();\n'+anchor)
        d=d.replace("    xinput_register();","    xinput_register();\n    ssss_register_dx_compat(); // SSSS_DX_COMPAT")
        dx.write_text(d)
    return ep,len(slots)
def cmake_append(marker,source):
    p=K/"CMakeLists.txt";s=p.read_text()
    if marker not in s:p.write_text(s+"\n"+source+"\n")
def config(preset,b):
    extra=[]
    if platform.system()=="Darwin":extra+=["-DCMAKE_OSX_DEPLOYMENT_TARGET="+("26.0" if preset=="ios-stub" else "15.0")]
    else:extra+=["-DSDL_X11=OFF","-DSDL_WAYLAND=OFF","-DSDL_UNIX_CONSOLE_BUILD=ON"]
    run(["cmake","--preset",preset,"-B",str(b),"-DRECOMP_GAME_DIR="+str(G),
         "-DPOP_BUILD_ROOT="+str(R/"build"),"-DRECOMP_VIDEO=OFF","-DPython3_EXECUTABLE="+sys.executable,*extra],cwd=K)
def audit():
    print("[1/3] Prepare exact PE and import metadata",flush=True)
    _,total=setup()
    cmake_append("SSSS_AUDIT",f'''
# SSSS_AUDIT
if(NOT IOS AND NOT ANDROID)
 add_executable(ssss_import_audit "{HERE/"audit.cpp"}")
 target_include_directories(ssss_import_audit PRIVATE "{K}" "{R}")
 target_link_libraries(ssss_import_audit PRIVATE recomp_platform recomp_runtime recomp_dx_null)
 pop_link_gen(ssss_import_audit)
 set_target_properties(ssss_import_audit PROPERTIES RUNTIME_OUTPUT_DIRECTORY "{R}")
endif()
''')
    b=R/"mac-build"
    print("[2/3] Build and load actual PE with kit runtime",flush=True)
    config("macos-stub" if platform.system()=="Darwin" else "linux-stub",b)
    run(["cmake","--build",str(b),"--config","Release","--target","ssss_import_audit","--parallel","4"],cwd=K)
    exe=R/"ssss_import_audit"
    if not exe.exists():exe=R/"Release/ssss_import_audit"
    result=subprocess.run([str(exe),str(EXE)],cwd=K,capture_output=True,text=True,timeout=120)
    if result.returncode:
        print(result.stdout[-4000:],flush=True)
        print(result.stderr[-6000:],flush=True)
        raise RuntimeError(f"Import audit failed with status {result.returncode}")
    counts=collections.Counter();dlls=collections.defaultdict(collections.Counter);inventory=[]
    for line in result.stdout.splitlines():
        if line.startswith("SSSS_SLOT\t"):
            _,d,n,s=line.split("\t",3);counts[s]+=1;dlls[d][s]+=1;inventory.append({"dll":d,"name":n,"status":s})
    if sum(counts.values())!=total:raise RuntimeError("Incomplete audit")
    tests=re.search(r"SSSS_COMPAT_ABI_TESTS (\d+) (\d+)",result.stdout)
    if not tests or int(tests.group(2)):raise RuntimeError("ABI tests did not pass")
    report("compat-abi.json",{"checks":int(tests.group(1)),"failures":0,"synthetic_only":True})
    (O/"import-inventory.json").write_text(json.dumps(inventory,indent=2))
    if counts["registered"]<=154:raise RuntimeError("No registered-handler coverage improvement")
    print("[3/3] Exact registration coverage; not runtime semantic validation",flush=True)
    report("import-coverage.json",{"iat_slots":total,"coverage":dict(counts),"per_dll":{d:dict(c) for d,c in dlls.items()},"game_executed":False})
    if platform.system()=="Linux":
        print("Linux preflight: compile full portable host before acquiring macOS runner",flush=True)
        run(["cmake","--build",str(b),"--config","Release","--target","recomp_app","launcher_tests","--parallel","4"],cwd=K)
        run(["ctest","--test-dir",str(b),"-R","^launcher_tests$","--output-on-failure"],cwd=K)
        report("portable-host.json",{"linux_portable_host_linked":True,"launcher_tests_passed":True,"game_executed":False})
def prepare_native():
    print("[1/3] Reuse private AOT archive and regenerate dispatch",flush=True)
    ep,_=setup();lib=R/"libssss_aot.a"
    with zipfile.ZipFile(R/"cfg.zip") as z:
        m=json.loads(z.read("cfg-result.json"))
        if not m["link_check_passed"] or not m["entrypoint_compiled"] or m["source_sha256"]!=prior.EXE[2]:raise RuntimeError("Wrong library")
        with z.open("libssss_aot.a") as f,lib.open("wb") as o:shutil.copyfileobj(f,o,8*1024**2)
        (R/"cpu.h").write_bytes(z.read("cpu.h"))
    symbols=subprocess.check_output(["xcrun","nm","-gU",str(lib)],text=True)
    addrs=sorted({int(x,16) for x in re.findall(r'\b_L_([0-9A-Fa-f]{8})\s*$',symbols,re.M)})
    if len(addrs)!=150512 or ep not in addrs:raise RuntimeError("Symbol mismatch")
    members=subprocess.check_output(["xcrun","ar","-t",str(lib)],text=True).splitlines()
    for n in ["cfg-dispatch.o","guest-memory-ios.o"]:
        if members.count(n)!=1:raise RuntimeError("Unexpected member "+n)
    run(["xcrun","ar","-d",str(lib),"cfg-dispatch.o","guest-memory-ios.o"])
    with (R/"native_registry.inc").open("w") as f:
        for a in addrs:f.write(f"extern void L_{a:08X}(CPU*);\n")
        f.write("static const Entry registry[]={\n")
        for a in addrs:f.write(f"{{0x{a:08X}u,L_{a:08X}}},\n")
        f.write("};\n")
    from dispatch_modes import select_native
    p=K/"tools/gen_stub_translation.py"
    p.write_text(select_native(p.read_text()))
    print("SSSS_NATIVE_DISPATCH_SELECTED",flush=True)
    cmake_append("SSSS_IOS_BRIDGE",f'''
# SSSS_IOS_BRIDGE
if(IOS AND TARGET recomp_app)
 target_sources(recomp_app PRIVATE "{HERE/"aot_bridge.c"}" "{HERE/"host_bridge.cpp"}")
 target_include_directories(recomp_app PRIVATE "{HERE}" "{R}" "{K}")
 if(DEFINED ENV{{SSSS_VC10_SCOPED}} AND "$ENV{{SSSS_VC10_SCOPED}}" STREQUAL "1")
  target_sources(recomp_app PRIVATE "{R.parent/'ssss-jump-check'/'candidate.c'}" "{HERE.parent/'ssss-jumps'/'checkpoint.c'}")
  target_include_directories(recomp_app PRIVATE "{HERE.parent/'ssss-jumps'}")
  target_compile_definitions(recomp_app PRIVATE SSSS_VC10_SCOPED=1)
 endif()
 target_link_libraries(recomp_app PRIVATE "{lib}")
 set_target_properties(recomp_app PROPERTIES XCODE_ATTRIBUTE_STRIP_INSTALLED_PRODUCT NO XCODE_ATTRIBUTE_COPY_PHASE_STRIP NO
    XCODE_ATTRIBUTE_IPHONEOS_DEPLOYMENT_TARGET 26.0 XCODE_ATTRIBUTE_TARGETED_DEVICE_FAMILY "1,2")
endif()
''')
    report("native-base.json",{"entries":len(addrs),"entrypoint":ep})

def native_addresses(lib):
    symbols=subprocess.check_output(["xcrun","nm","-gU",str(lib)],text=True)
    return sorted({int(x,16) for x in re.findall(r'\b_L_([0-9A-Fa-f]{8})\s*$',symbols,re.M)})
def write_registry(addrs):
    with (R/"native_registry.inc").open("w") as f:
        for a in sorted(addrs):f.write(f"extern void L_{a:08X}(CPU*);\n")
        f.write("static const Entry registry[]={\n")
        for a in sorted(addrs):f.write(f"{{0x{a:08X}u,L_{a:08X}}},\n")
        f.write("};\n")
def ios():
    import hashlib
    lib=R/"libssss_aot.a"
    ep=json.loads((O/"native-base.json").read_text())["entrypoint"]
    addrs=native_addresses(lib)
    smoke=json.loads((O/"real-startup.json").read_text())
    if not smoke["crt_initializers_completed"] or smoke["native_entries"]!=len(addrs):raise RuntimeError("Startup gate failed")
    with lib.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=smoke["ios_archive_sha256"]:raise RuntimeError("Archive changed after startup")
    if len(addrs)<150512 or ep not in addrs:raise RuntimeError("Native registry regression")
    print("[2/3] Compile and link iOS Metal host and actual native library",flush=True)
    # The upstream iPad-only bundle defaults to 17.0; match our ARM64 iOS 26 objects.
    plist=K/"host/Info-ios.plist.in"
    ptext=plist.read_text().replace("<key>MinimumOSVersion</key><string>17.0</string>","<key>MinimumOSVersion</key><string>26.0</string>").replace("<key>UIDeviceFamily</key><array><integer>2</integer></array>","<key>UIDeviceFamily</key><array><integer>1</integer><integer>2</integer></array>")
    plist.write_text(ptext)
    b=R/"ios-build";config("ios-stub",b)
    run(["cmake","--build",str(b),"--config","Release","--target","recomp_app","--parallel","3","--","CODE_SIGNING_ALLOWED=NO"],cwd=K)
    print("[3/3] Verify linked entrypoint and bridge",flush=True)
    apps=list(b.rglob("SSSS2iOS.app"))+list((R/"build").rglob("SSSS2iOS.app"))
    app=next((a for a in apps if (a/"SSSS2iOS").is_file()),None)
    if not app:raise RuntimeError("App not found")
    exe=app/"SSSS2iOS";nm=subprocess.check_output(["xcrun","nm",str(exe)],text=True)
    if f"_L_{ep:08X}" not in nm or "_ssss_bridge_enter" not in nm:raise RuntimeError("Bridge not linked")
    desc=subprocess.check_output(["file",str(exe)],text=True)
    if "arm64" not in desc or "Mach-O" not in desc:raise RuntimeError("Wrong architecture")
    report("native-host.json",{"native_entries":len(addrs),"entrypoint_linked":True,"metal_host_linked":True,"shared_guest_memory":True,"game_executed":False,"ipa_distributed":False,"limitations":["kit hook metadata still stub","x87, stack return ABI, threads and callbacks unvalidated","no authentication substitution"]})
if __name__=="__main__":{"fetch":fetch,"audit":audit,"ios":ios}[sys.argv[1]]()
