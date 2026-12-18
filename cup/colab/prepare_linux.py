"""Registered Cuphead NSP family to verified offline shader boundary."""
import hashlib, inspect, json, os, platform, shutil, subprocess, sys
from pathlib import Path
from progress import say,watch,digest_pair
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
def require(ok,message):
    if not ok: raise RuntimeError(message)
class MetalBoundary(BaseException): pass
def ensure_linux_native_extractor(engine: Path, cache_root: Path, module) -> Path:
    """Publish the repo's real LibHac nx_extract for Linux; the committed binary is macOS-only.

    Never replace engine/dm/tools/nx_extract_bin/nx_extract: it is the locked
    universal Mach-O needed later by the Apple GitHub Actions build.
    """
    arch = platform.machine().lower()
    runtime_id = {"x86_64": "linux-x64", "amd64": "linux-x64",
                  "aarch64": "linux-arm64", "arm64": "linux-arm64"}.get(arch)
    require(runtime_id is not None, f"unsupported Linux CPU architecture: {arch}")
    expected_sha = module.nx_extract_source_sha(engine)
    target = (cache_root / "native-tools" / runtime_id / expected_sha / "nx_extract")
    cache_root.mkdir(parents=True, exist_ok=True)

    def check_extractor(path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            status = subprocess.run([str(path), "--source-sha"], capture_output=True,
                                    text=True, timeout=60, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        return status.returncode == 0 and status.stdout.strip() == expected_sha

    if check_extractor(target):
        print(f"[CH2iOS] Reusing verified Linux nx_extract: {target}", flush=True)
        return target

    require(shutil.which("dotnet") is not None, "dotnet 10 SDK is missing")
    for exe in ("clang", "gcc"):
        require(shutil.which(exe) is not None, f"NativeAOT requires {exe}; install Linux dependencies")
    project = engine / "dm" / "tools" / "nx_extract" / "nx_extract.csproj"
    require(project.is_file(), f"nx_extract C# project is missing: {project}")
    target_dir = target.parent
    output_dir = target_dir / "publish"
    output_dir.mkdir(parents=True, exist_ok=True)
    command = [
        "dotnet", "publish", str(project), "--configuration", "Release",
        "--runtime", runtime_id, "--self-contained", "true",
        "--nologo", "--verbosity", "minimal",
        "--artifacts-path", str(target_dir / "artifacts"),
        "--output", str(output_dir),
    ]
    print(f"[CH2iOS] Building real NXNative LibHac nx_extract as Linux NativeAOT "
          f"({runtime_id}, source {expected_sha}); keeping the macOS binary intact.", flush=True)
    log_file = target_dir / "dotnet-publish.log"
    watch(command,"NativeAOT nx_extract",output_dir,log_file)
    built = output_dir / "nx_extract"
    require(check_extractor(built),
            f"Linux nx_extract did not run with the expected embedded source hash "
            f"{expected_sha}; see {log_file}")
    # Reuse an already-verified artifact on next run. The temporary binary
    # is never pushed to GitHub, does not alter the macOS engine, and is
    # independent of NSP contents / secrets.
    import os
    os.replace(built, target)
    require(check_extractor(target), f"installed Linux nx_extract is invalid: {target}")
    print(f"[CH2iOS] Linux nx_extract passed --source-sha: {expected_sha}", flush=True)
    return target


def run(engine,source,keys,work):
    engine,source,keys,work=map(lambda p:Path(p).resolve(),(engine,source,keys,work))
    require(platform.system()=="Linux","Linux required")
    require(subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==C["engine_pin"],"Engine pin mismatch")
    for p in (engine/"scripts",engine/"dm/tools",engine/"dm/games",engine/"dm/gfx/tools"):sys.path.insert(0,str(p))
    import build_ipa_from_nsp as b
    from portable import install
    install(b)
    b.NX_EXTRACT=str(ensure_linux_native_extractor(engine,work.parent/"native-cache",b))
    files=sorted(source.glob("*.nsp"))
    require(len(files)==3 and all(b.is_package(p) for p in files),"Exactly three valid NSP containers required")
    say("Validando CNMT e chaves dos três NSPs")
    with b.package_reader(engine,keys,b.tool_env()) as reader:
        app,family=b.scan_nsps(source,reader.contents,int(C["title_id"],16))
        reader.check_keys(family)
    require(app==int(C["title_id"],16) and family["base"] is not None and family["base_version"]==0,"Wrong base")
    require([x[0] for x in family["updates"]]==[655360],"Required update v655360 missing or ambiguous")
    require(len(family["dlc"])==1,"Expected one DLC")
    require(family["base"].name=="base.nsp" and family["updates"][0][1].name=="update.nsp" and family["dlc"][0][2].name=="dlc.nsp","Arquivos base/update/dlc trocados")
    require(int(family["dlc"][0][0])==int(C["title_id"],16)+0x1001,"DLC title ID mismatch")
    fingerprints={}
    for p in files:
        fingerprints[p.name]=digest_pair(p)[0]
    source_sha=hashlib.sha256(json.dumps(fingerprints,sort_keys=True).encode()).hexdigest()
    os.environ.update(J="1",DMSH_PROCS="2",DM_REWRITE_J="1",DM_RENDER_SCALE="1.0",DM_SHOW_FPS="1")
    b.check_prereqs=lambda *a,**k:None
    b.check_metal=lambda *a,**k:None
    say("Família Cuphead validada: base v0 + v655360 + DLC index 1")
    orig=b.rewrite
    def checked_rewrite(py,repo,exe_dir,*a,**k):
        say("REWRITE · validando Build IDs dos módulos")
        require({m:b.build_id(exe_dir/m) for m in C["build_ids"]}==C["build_ids"],"Unregistered NSO build IDs")
        return orig(py,repo,exe_dir,*a,**k)
    b.rewrite=checked_rewrite
    split=b.split_shaders
    def checked_split(*a,**k):
        say("SHADER SPLIT · iniciando leitura offline Unity/NVN")
        result=split(*a,**k)
        say("SHADER SPLIT · terminado pelo NXNative")
        return result
    b.split_shaders=checked_split
    def no_host(*a,**k):raise RuntimeError("Unexpected Apple host dependency before offline split")
    b.build_mac_host=no_host
    sig=inspect.signature(b.build_shaders)
    def boundary(*a,**k):
        g=sig.bind(*a,**k).arguments["g"]
        count=len(b.shader_keys(g))
        require(count>=3000,"Incomplete Cuphead shader keys")
        raise MetalBoundary(count)
    b.build_shaders=boundary
    work.mkdir(parents=True,exist_ok=True)
    (work/"linux-stage.json").unlink(missing_ok=True)
    try:
        b.main(b.parse_args([str(source),"-k",str(keys),"--title-id",C["title_id"],"--expect-title-id",C["title_id"],"--package",C["package_version"],"--platform","ios","--romfs","separate","--gpu",C["gpu"],"--language",C["language"],"--app-name","Cuphead","--work-dir",str(work),"--profile-out",str(work/"profile"),"--out",str(work/"not-built.ipa"),"--progress","lines"]))
    except MetalBoundary as e:
        say(f"Limite Metal atingido · {int(e.args[0]):,} shader keys · validando saídas")
        try:b.PROG.close(ok=True)
        except Exception:pass
        game=work/"extract/v655360"
        require((game/"RomFS.img").is_file() and (work/"aoc/1.img").is_file(),"Missing RomFS or DLC image")
        require((b.rfs.source(game)/"Data/globalgamemanagers").is_file(),"Incorrect RomFS marker")
        require({m:b.build_id(game/"ExeFS"/m) for m in C["build_ids"]}==C["build_ids"],"Extracted NSO mismatch")
        require(any((p/"icon.jpg").is_file() for p in (game,work/"extract/v0")),"Original game icon missing")
        for m in C["build_ids"]:require((work/"patched_v655360"/(m+".patched.bin")).is_file(),"Missing rewritten "+m)
        for n in ("patched_v655360.key","shader/pkg.key","shader/pkg.outputs.key"):require((work/n).is_file(),"Missing "+n)
        stage={**{k:C[k] for k in ("patch_id","engine_pin","title_id","package_version")},"stage":"build_shaders","shader_count":int(e.args[0]),"source_sha256":source_sha,"source_files":fingerprints}
        (work/"linux-stage.json").write_text(json.dumps(stage,indent=2)+"\n")
        print(json.dumps(stage,indent=2),flush=True)
        return stage
    raise RuntimeError("Offline stage did not reach Metal boundary")
if __name__=="__main__":run(*sys.argv[1:5])
