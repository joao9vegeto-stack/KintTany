"""RE Engine NUP: perform the registered-profile stages until the Metal boundary."""
import json, os, sys, platform, subprocess, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
class MacRequired(BaseException): pass
def load_builder(engine):
    engine=Path(engine).resolve()
    head=subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()
    if head!=C["engine_pin"]: raise RuntimeError("Wrong engine checkout")
    for p in (engine/"scripts",engine/"dm/tools",engine/"dm/games",engine/"dm/gfx/tools"):
        sys.path.insert(0,str(p))
    import build_ipa_from_nsp as b
    return b
def verified_family(b, tid, fam):
    """Accept a merged base only when both NSO build IDs match the registered update."""
    import tempfile
    target=int(C["package_version"][1:])
    updates=dict(fam["updates"])
    print("NUP metadata:", f"{tid:016X}", "base:", fam["base"] is not None,
          "updates:", sorted(updates), flush=True)
    if tid!=int(C["title_id"],16):
        raise RuntimeError("Unexpected program ID")
    pkg=updates.get(target)
    merged=False
    if pkg is None:
        if updates or fam["base"] is None:
            raise RuntimeError("Registered version absent; actual updates: "+str(sorted(updates)))
        pkg=fam["base"]
        merged=True
    with tempfile.TemporaryDirectory(prefix="prag-build-id-") as temp:
        dest=Path(temp)/"ExeFS"
        b.code_modules(fam,pkg,dest)
        actual={m:b.build_id(dest/m) for m in C["build_ids"]}
    print("NSO build IDs:",actual,flush=True)
    if actual!=C["build_ids"]:
        raise RuntimeError("NUP module build IDs differ from registered v196608; source preserved")
    if merged:
        # Upstream nsp_versions already supports a base's nonzero version.
        # Do not change any NUP bytes or pretend it contains an update record.
        fam["base_version"]=target
        print("Verified merged base: use registered build v196608 (original NUP unchanged)",flush=True)
    return tid,fam

def validate_source(engine, source):
    b=load_builder(engine)
    tid,fam=b.scan_nup(Path(source),int(C["title_id"],16))
    try:
        verified_family(b,tid,fam)
        print("NUP verified:", f"{tid:016X}", C["package_version"], "DLC IDs:", [f"{x[0]:016X}" for x in fam["dlc"]],flush=True)
        return tid
    finally:
        fam["nup"].close()

def run(engine,source,work,*,verified_source_sha256=None):
    if platform.system()!="Linux" or sys.version_info<(3,12):
        raise RuntimeError("Linux Python 3.12+ required")
    engine,source,work=map(lambda p:Path(p).resolve(),(engine,source,work))
    b=load_builder(engine)
    if verified_source_sha256 is not None:
        import re
        if not re.fullmatch(r"[a-f0-9]{64}",verified_source_sha256) or source!=work or not b.existing_build_folder(work):
            raise RuntimeError("Invalid verified extracted-workspace input")
        tid,fam=b.scan_existing_build(work,int(C["title_id"],16))
        if tid!=int(C["title_id"],16) or [v for v,_ in fam["updates"]]!=[int(C["package_version"][1:])]:
            raise RuntimeError("Wrong extracted title/version")
        exe=work/"extract"/C["package_version"]/"ExeFS"
        if {m:b.build_id(exe/m) for m in C["build_ids"]}!=C["build_ids"]:
            raise RuntimeError("Wrong original ExeFS build IDs")
        print("Verified original extracted input; no NUP required",flush=True)
    elif not source.is_file():
        raise RuntimeError("Original NUP required unless verified extracted provenance was supplied")
    original_scan=b.scan_nup
    def scan_verified(*args,**kwargs):
        tid,fam=original_scan(*args,**kwargs)
        try:
            return verified_family(b,tid,fam)
        except BaseException:
            fam['nup'].close()
            raise
    b.scan_nup=scan_verified
    os.environ.update(J="1",DMSH_PROCS="2",DM_REWRITE_J="1",DM_RENDER_SCALE="1.0",DM_SHOW_FPS="1")
    # A registered RE Engine profile has an offline SDF reader; no UE/Oodle
    # backports or arbitrary shader-table modifications.
    b.check_prereqs=lambda *a,**k:None
    b.check_metal=lambda *a,**k:None
    # NUP is parsed by pack_nup, never by the macOS nx_extract executable.
    b.find_nx_extract=lambda *a,**k:None
    from portable import install
    install(b)
    original_rewrite=b.rewrite
    def verified_rewrite(py, repo, exe_dir, *a, **k):
        for m,bid in C["build_ids"].items():
            if b.build_id(exe_dir/m)!=bid: raise RuntimeError("Unregistered module build: "+m)
        return original_rewrite(py,repo,exe_dir,*a,**k)
    b.rewrite=verified_rewrite
    def stop(name):
        def boundary(*a,**kw): raise MacRequired(name)
        return boundary
    for name in ("build_mac_host","build_shaders","build_vk_shaders","build_gl_shaders"):
        if not hasattr(b,name): raise RuntimeError("Missing upstream stage "+name)
        setattr(b,name,stop(name))
    opts=[str(source),"--title-id",C["title_id"],"--expect-title-id",C["title_id"],"--package","v196608","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","PRAGMATA","--work-dir",str(work),"--profile-out",str(work/"profile"),"--out",str(work/"not-built.ipa"),"--progress","lines"]
    (work/"linux-stage.json").unlink(missing_ok=True)
    try: b.main(b.parse_args(opts))
    except MacRequired as e:
        if str(e)!="build_shaders": raise RuntimeError("Unexpected Mac dependency before completed offline split: "+str(e))
        game=work/"extract/v196608"
        for p in (game/"RomFS.img",game/"ExeFS/main",game/"ExeFS/main.npdm",work/"patched_v196608/main.patched.bin",work/"patched_v196608/sdk.patched.bin",work/"patched_v196608.key",work/"shader/pkg.key",work/"shader/pkg.outputs.key"):
            if not p.is_file() or not p.stat().st_size: raise RuntimeError("Missing prepared artifact: "+str(p))
        for m,bid in C["build_ids"].items():
            if b.build_id(game/"ExeFS"/m)!=bid: raise RuntimeError("Unregistered module build: "+m)
        if not (b.rfs.source(game)/"re_chunk_000.pak").is_file(): raise RuntimeError("Wrong RomFS marker")
        profile=engine/"dm/games"/C["title_id"]
        local=work/"profile"/C["title_id"]
        table=(local/"shader_map.tsv") if (local/"shader_map.tsv").is_file() else profile/"shader_map.tsv"
        rows={c[3] for line in table.read_text().splitlines() if len(c:=line.split("\t"))>4 and c[0].endswith(".bin")}
        if len(rows)<4: raise RuntimeError("Incomplete shader map: "+str(len(rows)))
        if verified_source_sha256 is not None: sha=verified_source_sha256
        else:
            with source.open("rb") as f: sha=hashlib.file_digest(f,"sha256").hexdigest()
        result={**{k:C[k] for k in ("patch_id","engine_pin","title_id","package_version")},"stage":"build_shaders","shader_count":len(rows),"source_sha256":sha}
        (work/"linux-stage.json").write_text(json.dumps(result,indent=2)+"\n")
        print("Linux milestone:",result,flush=True)
        return result
    raise RuntimeError("Unexpected completion without Metal boundary")
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("engine");p.add_argument("source");p.add_argument("work")
    a=p.parse_args();run(a.engine,a.source,a.work)
