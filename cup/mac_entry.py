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
shard=os.environ.get("CUP_SHARD_INDEX")
class ShardDone(BaseException): pass
shader_ready=False
if shard is None:
    import inspect
    original_final_build=b.build_shaders
    def final_build(*a,**k):
        global shader_ready
        bound=inspect.signature(original_final_build).bind(*a,**k)
        stage=json.loads((work/"linux-stage.json").read_text())
        count=len(b.shader_keys(bound.arguments["g"]))
        if count!=stage["shader_count"]:raise RuntimeError("Final shader key count mismatch")
        result=original_final_build(*a,**k)
        shader_ready=True
        print("CH2iOS: verified original shader pipeline completed",count,"keys; player features still unapplied",flush=True)
        return result
    b.build_shaders=final_build
if shard is not None:
    from mac_shards import assign_keys
    import inspect
    original_build=b.build_shaders
    def shard_build(*a,**k):
        bound=inspect.signature(original_build).bind(*a,**k)
        g=bound.arguments["g"]
        sh=bound.arguments["sh"]
        keys=sorted(b.shader_keys(g))
        stage=json.loads((work/"linux-stage.json").read_text())
        if len(keys)!=stage["shader_count"]:raise RuntimeError("Shader key count mismatch")
        count=int(os.environ["CUP_SHARD_COUNT"])
        index=int(shard)
        pairs=[]
        for name in ("shader_pairs.tsv","pso_pairs.tsv"):
            p=g.table(name)
            if not p.is_file():p=sh/name
            if p.is_file():
                for line in p.read_text().splitlines():
                    if line.strip() and not line.lstrip().startswith("#"):
                        cols=line.split();
                        if len(cols)>=2:pairs.append(tuple(cols[:2]))
        groups=assign_keys(keys,pairs,count)
        chosen=groups[index]
        (work/"shard-keys.json").write_text(json.dumps(chosen))
        print("Distributed Metal assignment:",index,"of",count,"unique base keys:",len(chosen),"total:",len(keys),flush=True)
        return original_build(*a,**k)
    b.build_shaders=shard_build
def guarded_run(cmd,*a,**k):
    if any(Path(str(x)).name=="shader_split.py" for x in cmd):
        raise RuntimeError("Linux shader split cache invalidated; repair handoff rather than repeat on Mac")
    if shard is not None and len(cmd)>=2 and Path(str(cmd[1])).name=="own_compilers.py":
        if len(cmd)!=4:raise RuntimeError("Unexpected upstream shader command")
        keyfile=work/"shard-keys.json"
        if not keyfile.is_file():raise RuntimeError("No assigned keys")
        wrapper=Path(__file__).with_name("shard_argv.py")
        original_run([cmd[0],wrapper,*cmd[1:],keyfile],*a,**k)
        (work/"shard-complete.json").write_text(json.dumps({"index":int(shard),"count":int(os.environ["CUP_SHARD_COUNT"]),"keys":len(json.loads(keyfile.read_text()))}))
        raise ShardDone()
    if shard is None and len(cmd)>=2 and Path(str(cmd[1])).resolve()==(engine/"dm/ios/tools/build_ipa.sh").resolve():
        if not shader_ready:
            raise RuntimeError("Refusing player feature patch before shader pipeline completion")
        from player_features import apply,packing_profile
        env=k.get("env")
        if not isinstance(env,dict):raise RuntimeError("Missing IPA packing environment")
        from unity_resolution_audit import audit
        audit(engine,work)
        from native_resolution import native_resolution
        with packing_profile(engine,work,env,C["title_id"]), native_resolution(work,env):
            apply(engine)
            return original_run(cmd,*a,**k)
    return original_run(cmd,*a,**k)
b.run=guarded_run
original_parallel=b.proc_group.run_parallel
def guarded_parallel(*a,**k):
    if k.get("tool")=="patch_nso.py":
        raise RuntimeError("Linux rewrite cache invalidated; repair handoff rather than repeat on Mac")
    return original_parallel(*a,**k)
b.proc_group.run_parallel=guarded_parallel
opts=[str(work),"--title-id",C["title_id"],"--expect-title-id",C["title_id"],"--package","v655360","--platform","ios","--romfs","separate","--gpu",C["gpu"],"--language",C["language"],"--app-name","Cuphead","--work-dir",str(work),"--profile-out",str(work/"profile"),"--out",str(out),"--progress","lines"]
# Force the original extracted control-data icon; do not allow a generic fallback.
icons=[work/"extract"/C["package_version"]/"icon.jpg",work/"extract/v0/icon.jpg"]
icon=next((p for p in icons if p.is_file() and p.stat().st_size>3),None)
if icon is None:raise RuntimeError("Original game icon missing from Linux handoff")
with icon.open("rb") as f:
    if f.read(3)!=bytes((255,216,255)):raise RuntimeError("Invalid original game JPEG icon")
print("Original game icon:",icon,flush=True)
opts.extend(["--icon",str(icon)])
try:
    b.main(b.parse_args(opts))
except ShardDone:
    print("Distributed Metal shard finished; final IPA assembly deferred",flush=True)
    sys.exit(0)
if shard is not None:raise RuntimeError("Shard did not reach its designated compilation boundary")
