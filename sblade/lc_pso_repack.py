"""Signing-only repair. No Xcode build, game rewrite, shader or PSO compilation."""
import hashlib, json, os, plistlib, re, shutil, stat, subprocess, zipfile
from pathlib import Path

PREFIX = "Payload/DmIOS.app/"
SOURCE_SHA = "77951999a3fa32f1dec231d8d60c6213bf739c7e"
SOURCE_RUN = "48439834733"
BLOCK = 64 * 1024**2

def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()

def require(ok, msg):
    if not ok: raise RuntimeError(msg)

def run(*args):
    subprocess.run([str(x) for x in args], check=True)

def externalize_pso(app, out):
    """Keep GPU Mach-O archives OUT of the bundle scanned by iOS signers."""
    pso = app / "pso"
    if not pso.exists(): return None
    files = sorted(pso.iterdir())
    archives = [p for p in files if p.suffix == ".mtl4a"]
    require(archives and all(p.is_file() and not p.is_symlink() for p in files), "Invalid pipeline directory")
    require(all(re.fullmatch(r"applegpu_g18p(?:-part-\d+-of-\d+|-prewarm-\d+)?\.mtl4a(?:\.keys)?|prebuilt\.tsv|archive\.tsv|rest_pairs\.tsv", p.name) for p in files), "Unexpected pipeline resource")
    require((pso / "prebuilt.tsv").is_file(), "Missing PSO stamp")
    stamp=(pso/"prebuilt.tsv").read_text()
    require("depth\tnear=0\n" in stamp, "Unexpected PSO depth mode")
    out.mkdir(parents=True, exist_ok=True)
    sidecar = out / "pso-offline.zip"
    expected = {p.name: sha(p) for p in files}
    with zipfile.ZipFile(sidecar, "w", allowZip64=True) as z:
        for p in files: z.write(p, "pso-offline/" + p.name, compress_type=zipfile.ZIP_STORED)
    with zipfile.ZipFile(sidecar) as z:
        require(set(z.namelist()) == {"pso-offline/"+n for n in expected}, "Sidecar member mismatch")
        for n,digest in expected.items():
            with z.open("pso-offline/"+n) as f:
                require(hashlib.file_digest(f,"sha256").hexdigest()==digest, "Sidecar checksum mismatch: "+n)
    shutil.rmtree(pso)
    env=app/"dm/env.txt"
    lines=env.read_text().splitlines() if env.exists() else []
    lines=[l for l in lines if not l.strip().startswith("DM_PSO_BUNDLE=")]
    # The pinned iOS main.m loads dm/env.txt then chdir(Documents);
    # arch_plan() resolves this relative directory. Missing directory falls
    # back to local pipeline preparation without blocking boot.
    env.write_text("\n".join(lines+["# Optional external GPU archive; never sign as an iOS executable.","DM_PSO_BUNDLE=pso-offline"])+"\n")
    require(not list(app.rglob("*.mtl4a")), "GPU archive still inside app")
    return {"sidecar":sidecar.name,"sha256":sha(sidecar),"archive_files":expected,
            "bytes":sidecar.stat().st_size,"install_directory":"Documents/pso-offline",
            "optional":True,"env":"DM_PSO_BUNDLE=pso-offline"}

def main():
    from runtime_repack import assert_guest_pages_identical
    from mac_build import validate
    handoff=validate()
    require(handoff["mode"]=="lc-pso-repack-v1" and os.environ["GITHUB_REF"]=="refs/heads/SBlade2iOS","Wrong build mode/branch")
    temp=Path(os.environ["RUNNER_TEMP"])
    src=temp/"sblade-source14"; out=temp/"sblade-output"; work=temp/"sblade-work"
    logs=work/"logs"; logs.mkdir(parents=True,exist_ok=True); out.mkdir(exist_ok=True)
    ipas=list(src.glob("*.ipa"))
    require(len(ipas)==1,"Expected one Run 14 IPA")
    source=ipas[0]; report=json.loads((src/"build-report.json").read_text())
    require(report["github_sha"]==SOURCE_SHA and str(report["run_id"])==SOURCE_RUN,"Incorrect source run")
    require(sha(source)==report["ipa_sha256"] and source.stat().st_size==report["ipa_size"],"Run 14 IPA integrity mismatch")
    package=work/"package"; package.mkdir()
    old_exe=work/"original-DmIOS"
    with zipfile.ZipFile(source) as z:
        names=set(z.namelist())
        require(len(names)==len(z.infolist()),"Duplicate ZIP members")
        marker=z.read(PREFIX+"romfs.id")
        require(b"0400341027E14000" in marker,"Wrong title")
        shader_names=[n for n in names if re.fullmatch(re.escape(PREFIX)+r"msl/b-[^/]+\.img(?:\.\d+)?",n)]
        require(shader_names,"Missing shader image")
        shader_hashes={}
        for n in shader_names:
            with z.open(n) as f: shader_hashes[n]=hashlib.file_digest(f,"sha256").hexdigest()
        require(report["shader_image_sha256"] in shader_hashes.values(),"Shader hash mismatch")
        methods={}
        for info in z.infolist():
            p=Path(info.filename)
            require(not p.is_absolute() and ".." not in p.parts and p.parts[0]=="Payload","Invalid ZIP path")
            require(not stat.S_ISLNK(info.external_attr>>16),"Unexpected symlink")
            if info.is_dir(): continue
            dest=package/p; dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as f,dest.open("wb") as g: shutil.copyfileobj(f,g,BLOCK)
            require(dest.stat().st_size==info.file_size,"Truncated member")
            mode=(info.external_attr>>16)&0o777
            if mode: dest.chmod(mode)
            methods[info.filename]=info.compress_type
    app=package/PREFIX
    shutil.copy2(app/"DmIOS",old_exe)
    ent=work/"entitlements.plist"
    r=subprocess.run(["codesign","-d","--entitlements",":-",str(app/"DmIOS")],capture_output=True,check=True)
    require(r.stdout.strip(),"Source entitlements unavailable")
    ent.write_bytes(r.stdout); plistlib.loads(ent.read_bytes())
    pso=externalize_pso(app,out)
    require(pso is not None,"Run 14 missing expected PSO archive")
    # Resources changed; refresh ad-hoc signature without changing native code.
    run("codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
    run("codesign","--verify","--deep","--strict",app)
    checked=assert_guest_pages_identical(old_exe,app/"DmIOS")
    ipa=out/f"SBlade2iOS-{os.environ['GITHUB_RUN_NUMBER']}-{os.environ['GITHUB_SHA'][:8]}.ipa"
    with zipfile.ZipFile(ipa,"w",allowZip64=True) as z:
        for p in sorted((package/"Payload").rglob("*")):
            if p.is_file():
                n=p.relative_to(package).as_posix()
                method=methods.get(n,zipfile.ZIP_DEFLATED)
                z.write(p,n,compress_type=method,compresslevel=6 if method==zipfile.ZIP_DEFLATED else None)
    with zipfile.ZipFile(ipa) as z:
        require(z.read(PREFIX+"romfs.id")==marker,"RomFS identity changed")
        require(not any(n.endswith(".mtl4a") or n.startswith(PREFIX+"pso/") for n in z.namelist()),"Raw GPU archive in IPA")
        require(not any(n.lower().endswith("/romfs.img") for n in z.namelist()),"Unexpected RomFS")
        for n,digest in shader_hashes.items():
            with z.open(n) as f: require(hashlib.file_digest(f,"sha256").hexdigest()==digest,"Shader changed")
        require(b"DM_PSO_BUNDLE=pso-offline" in z.read(PREFIX+"dm/env.txt"),"External PSO configuration missing")
    report.update(github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],
                  source_run=14,source_ipa_sha256=sha(source),ipa_sha256=sha(ipa),ipa_size=ipa.stat().st_size,
                  guest_sections_verified=checked,shader_recompiled=0,game_code_rewritten=False,
                  romfs_downloaded=False,host_relinked=False,pso_recompiled=False,
                  lc_signing_repair=True,pso_external=pso,device_tested=False)
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    (logs/"lc-signing-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("LIVE CONTAINER PSO REPACK OK: no raw GPU archive in IPA; guest sections and shader bytes unchanged; optional PSO preserved.",flush=True)
if __name__=="__main__": main()
