"""Use the upstream Mac-only build stages; reject accidental Linux work."""
import json, os, sys
from pathlib import Path
C=json.loads((Path(__file__).resolve().parent/"config.json").read_text())
engine,work,out=map(lambda p:Path(p).resolve(),sys.argv[1:4])
for p in (engine/"scripts",engine/"dm/tools",engine/"dm/games",engine/"dm/gfx/tools"): sys.path.insert(0,str(p))
import build_ipa_from_nsp as b
from colab.portable import install
install(b)
original_run=b.run
def guarded_run(cmd,*a,**k):
    if any(Path(str(x)).name=="shader_split.py" for x in cmd):
        raise RuntimeError("Linux shader split cache invalidated; repair handoff rather than repeat on Mac")
    return original_run(cmd,*a,**k)
b.run=guarded_run
original_parallel=b.proc_group.run_parallel
def guarded_parallel(*a,**k):
    if k.get("tool")=="patch_nso.py":
        raise RuntimeError("Linux rewrite cache invalidated; repair handoff rather than repeat on Mac")
    return original_parallel(*a,**k)
b.proc_group.run_parallel=guarded_parallel
opts=[str(work),"--title-id",C["title_id"],"--expect-title-id",C["title_id"],"--package","v0","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","Resident Evil Requiem","--work-dir",str(work),"--profile-out",str(work/"profile"),"--out",str(out),"--progress","lines"]
b.main(b.parse_args(opts))
