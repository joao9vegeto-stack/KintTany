"""Linux-only NXNative preparation: stop at the first genuinely Mac-only operation."""
from pathlib import Path
import argparse, importlib.util, json, os, subprocess, sys, platform
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
class MacRequired(BaseException): pass
def run(engine, source, work):
    if platform.system()!="Linux" or sys.version_info<(3,12): raise RuntimeError("Linux Python 3.12+ required")
    engine,source,work=map(lambda x: Path(x).resolve(),(engine,source,work))
    assert subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==C["engine_pin"]
    sys.path.insert(0,str(ROOT))
    from engine_patch import apply
    apply(engine)
    os.environ.update(J="1",DMSH_PROCS="2",DM_RENDER_SCALE="1.0",DM_SHOW_FPS="1")
    for p in (engine/"scripts",engine/"dm/tools",engine/"dm/games",engine/"dm/gfx/tools"): sys.path.insert(0,str(p))
    import build_ipa_from_nsp as b
    # These upstream gates check Apple tooling; the Mac stage executes them unchanged.
    b.check_prereqs=lambda *a,**k: None
    b.check_metal=lambda *a,**k: None
    def stop(name):
        def boundary(*a,**kw): raise MacRequired(name)
        return boundary
    for name in ("build_mac_host","build_shaders","build_vk_shaders","build_gl_shaders"):
        if not hasattr(b,name): raise RuntimeError("Missing upstream stage "+name)
        setattr(b,name,stop(name))
    opts=[str(source),"--title-id",C["title_id"],"--package","v0","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","Stellar Blade","--work-dir",str(work),"--out",str(work/"not-built.ipa"),"--progress","lines"]
    (work/"linux-stage.json").unlink(missing_ok=True)
    try:
        b.main(b.parse_args(opts))
    except MacRequired as e:
        result={"stage":str(e),"patch_id":C["patch_id"],"engine_pin":C["engine_pin"],"title_id":C["title_id"],"package_version":"v0"}
        for p in (work/"extract/v0/RomFS.img",work/"extract/v0/ExeFS/main",work/"extract/v0/ExeFS/main.npdm",work/"profile"/C["title_id"]/"game.tsv",work/"patched_v0/main.patched.bin"):
            if not p.is_file() or not p.stat().st_size: raise RuntimeError("Missing prepared artifact: "+str(p))
        (work/"linux-stage.json").write_text(json.dumps(result,indent=2))
        print("Linux milestone:",result,flush=True)
        return result
    raise RuntimeError("Unexpected completion without Apple build boundary")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine");p.add_argument("source");p.add_argument("work")
    a=p.parse_args();run(a.engine,a.source,a.work)
