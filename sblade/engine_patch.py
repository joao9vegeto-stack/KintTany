"""Keep Unreal ray-tracing frequencies in the native NVN2 shader map."""
import ast, hashlib, json, subprocess
from pathlib import Path
C=json.loads((Path(__file__).parent/"config.json").read_text())
OLD="{0: ('vs',), 1: ('ms',), 2: ('ts',), 3: ('ps',), 4: ('gs',), 5: ('cs',)}.get(fr, ())"
NEW="{0: ('vs',), 1: ('ms',), 2: ('ts',), 3: ('ps',), 4: ('gs',), 5: ('cs',), 6: ('rt',), 7: ('rt',), 8: ('rt',), 9: ('rt',)}.get(fr, ())"
def apply(engine):
    engine=Path(engine)
    if subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()!=C["engine_pin"]:
        raise RuntimeError("Unexpected engine revision")
    candidates=list(engine.rglob("shader_split.py"))
    matches=[p for p in candidates if OLD in p.read_text() or NEW in p.read_text()]
    if len(matches)!=1: raise RuntimeError("Expected exactly one upstream RT validation site")
    p=matches[0]; s=p.read_text()
    if s.count(OLD)==1 and NEW not in s:
        s=s.replace(OLD,NEW)
    elif s.count(NEW)!=1 or OLD in s:
        raise RuntimeError("Unexpected RT validation layout")
    ast.parse(s)
    p.write_text(s)
    print("Experimental RT frequency mapping:",hashlib.sha256(s.encode()).hexdigest(),flush=True)
    return C["patch_id"]
