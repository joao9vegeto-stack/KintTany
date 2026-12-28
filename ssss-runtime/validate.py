"""Private PE loader validation and native link; no game execution."""
import hashlib,json,os,pathlib,re,shutil,subprocess,sys,zipfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"ssss-port"))
import inspect_pe as prior
import pefile
R=pathlib.Path(os.environ["RUNNER_TEMP"])/"ssss-runtime";R.mkdir(exist_ok=True)
OUT=pathlib.Path("build-ssss-runtime");OUT.mkdir(exist_ok=True)
HERE=pathlib.Path(__file__).resolve().parent
CFG=("136q81FsiwtGDxWkRGEZfw4EMMQpNO13j",675342347,"e5d62d49ae2289401033f650e3e7c5d326ef0fec8f0dcd14f8993d1cc279a206")
def fetch():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    info=json.loads(os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON"))
    credentials=service_account.Credentials.from_service_account_info(info,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=credentials,cache_discovery=False)
    prior.get(api,prior.EXE,R/"source.exe")
    prior.get(api,CFG,R/"cfg.zip")
def run(cmd):
    subprocess.run(cmd,check=True)
def build():
    print("[1/5] Verify saved ARM64 archive and private PE identity",flush=True)
    for spec,name in [(prior.EXE,"source.exe"),(CFG,"cfg.zip")]:
        h=hashlib.sha256()
        with (R/name).open("rb") as f:
            for b in iter(lambda:f.read(8*1024**2),b""):h.update(b)
        if h.hexdigest()!=spec[2]:raise RuntimeError("Hash mismatch")
    lib=R/"libssss_aot.a"
    with zipfile.ZipFile(R/"cfg.zip") as z:
        meta=json.loads(z.read("cfg-result.json"))
        if not meta["link_check_passed"] or not meta["entrypoint_compiled"] or meta["source_sha256"]!=prior.EXE[2]:
            raise RuntimeError("Wrong CFG archive")
        with z.open("libssss_aot.a") as f,lib.open("wb") as o:shutil.copyfileobj(f,o,8*1024**2)
        (R/"cpu.h").write_bytes(z.read("cpu.h"))
    pe=pefile.PE(str(R/"source.exe"))
    if pe.FILE_HEADER.Machine!=0x14c or pe.OPTIONAL_HEADER.Magic!=0x10b:raise RuntimeError("Wrong architecture")
    base=pe.OPTIONAL_HEADER.ImageBase
    ep=base+pe.OPTIONAL_HEADER.AddressOfEntryPoint
    imports=[(d.dll.decode("ascii").lower(),i.name.decode("ascii") if i.name else "#"+str(i.ordinal),i.address) for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports]
    with (R/"image.c").open("w") as f:
        f.write('#include "boot.h"\nstatic const SsssSection sections[]={\n')
        for s in pe.sections:
            f.write("{%du,%du,%du,%du,%du},\n"%(s.VirtualAddress,s.PointerToRawData,s.SizeOfRawData,s.Misc_VirtualSize,s.Characteristics))
        f.write("};\nstatic const SsssImport imports[]={\n")
        for n,(dll,name,a) in enumerate(imports):
            f.write("{0x%08xu,0x%08xu,%s,%s},\n"%(a,0x1ff00000+16*n,json.dumps(dll),json.dumps(name)))
        f.write("};\nconst SsssImage ssss_image={0x%xu,%du,%du,0x%xu,sections,sizeof sections/sizeof sections[0],imports,sizeof imports/sizeof imports[0]};\n"%(base,pe.OPTIONAL_HEADER.SizeOfImage,pe.OPTIONAL_HEADER.SizeOfHeaders,ep))
    print("[2/5] Compile loader and Win32 ABI test for macOS ARM64",flush=True)
    # Reuse the exact memory runtime source from the pinned project revision;
    # implement equivalent separate test adapter below for host-side tests.
    test=R/"test.c"
    test.write_text('#include "boot.h"\n#include <stdio.h>\n#include <stdlib.h>\nint main(int argc,char**argv){if(argc!=2)return 2;FILE*f=fopen(argv[1],"rb");if(!f)return 3;fseek(f,0,SEEK_END);long n=ftell(f);rewind(f);if(n<=0)return 4;void*b=malloc(n);if(!b||fread(b,1,n,f)!=(size_t)n)return 5;fclose(f);if(!ssss_map_image(b,n)||!ssss_abi_selftest())return 6;printf("PE_MAP_ABI_OK %zu/%zu\\n",ssss_supported_imports(),ssss_image.nimports);free(b);return 0;}\n')
    adapter=HERE/"memory.c"
    inc=["-I",str(R),"-I",str(HERE)]
    src=[str(HERE/"boot.c"),str(R/"image.c"),str(adapter)]
    run(["clang","-std=gnu11","-O2",*inc,*src,str(test),"-o",str(R/"test")])
    output=subprocess.check_output([str(R/"test"),str(R/"source.exe")],text=True).strip()
    print(output,flush=True)
    m=re.search(r"PE_MAP_ABI_OK (\d+)/(\d+)",output)
    if not m:raise RuntimeError("Missing verification")
    print("[3/5] Compile loader and import bridge as iOS ARM64 objects",flush=True)
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    flags=["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,"-std=gnu11","-O2",*inc]
    objs=[]
    # The existing archive already owns guest_memory and g_image_delta.
    for i,s in enumerate(src[:2]):
        o=R/f"boot{i}.o";run(flags+["-c",s,"-o",str(o)]);objs.append(str(o))
    print("[4/5] Replace static dispatch registry with strict import-aware registry",flush=True)
    symbols=subprocess.check_output(["xcrun","nm","-gU",str(lib)],text=True)
    addrs=sorted({int(x,16) for x in re.findall(r'\b_L_([0-9A-Fa-f]{8})\s*$',symbols,re.M)})
    if len(addrs)!=meta["total_compiled_entries"] or ep not in addrs:raise RuntimeError("Symbol mismatch")
    members=subprocess.check_output(["xcrun","ar","-t",str(lib)],text=True).splitlines()
    if members.count("cfg-dispatch.o")!=1:raise RuntimeError("Registry member mismatch")
    run(["xcrun","ar","-d",str(lib),"cfg-dispatch.o"])
    reg=R/"dispatch.c"
    with reg.open("w") as f:
        f.write('#include "cpu.h"\n#include <stdio.h>\nint ssss_import_dispatch(CPU*,uint32_t);\n')
        for a in addrs:f.write(f"extern void L_{a:08X}(CPU*);\n")
        f.write("typedef struct{uint32_t a;void(*fn)(CPU*);}Entry;\nstatic const Entry entries[]={\n")
        for a in addrs:f.write(f"{{0x{a:08X}u,L_{a:08X}}},\n")
        f.write('};\nsize_t ssss_registry_count(void){return sizeof entries/sizeof entries[0];}\n'
            'void dispatch(CPU*c,uint32_t a){if(ssss_import_dispatch(c,a))return;size_t l=0,h=ssss_registry_count();'
            'if(g_image_delta)abort();while(l<h){size_t m=l+(h-l)/2;if(entries[m].a<a)l=m+1;else h=m;}'
            'if(l<ssss_registry_count()&&entries[l].a==a){entries[l].fn(c);return;}fprintf(stderr,"UNRESOLVED_GUEST_TARGET %08x\\n",a);abort();}\n'
            'void dispatch_jmp(CPU*c,uint32_t a){dispatch(c,a);}\n')
    o=R/"dispatch.o";run(flags+["-c",str(reg),"-o",str(o)]);objs.append(str(o))
    print("[5/5] Force-load real AOT library and new runtime into iOS link check",flush=True)
    main=R/"main.c"
    main.write_text('#include "boot.h"\nextern size_t ssss_registry_count(void);\nint main(void){return ssss_registry_count()==0||ssss_supported_imports()==0;}\n')
    run(flags+[str(main),*objs,"-Wl,-force_load,"+str(lib),"-o",str(R/"ios-linkcheck")])
    desc=subprocess.check_output(["file",str(R/"ios-linkcheck")],text=True)
    if "Mach-O" not in desc or "arm64" not in desc:raise RuntimeError("Unexpected link target")
    result={"source_sha256":prior.EXE[2],"compiled_entries_reused":len(addrs),"entrypoint_linked":True,"actual_pe_mapped_on_macos_arm64":True,"iat_slots_patched":int(m.group(2)),"implemented_import_slots":int(m.group(1)),"unsupported_import_slots":int(m.group(2))-int(m.group(1)),"ios_native_link":True,"game_executed":False,"complete_game":False,"limitations":["Only a small subset of Win32 API implemented","No dynamic library loading, thread creation or exception handling yet","No D3D9 host ABI integration yet","No real guest code executed; no IPA generated"]}
    (OUT/"runtime.json").write_text(json.dumps(result,indent=2))
    print("SSSS_RUNTIME_LINK_OK",json.dumps(result),flush=True)
if __name__=="__main__":{"fetch":fetch,"build":build}[sys.argv[1]]()
