"""Pass a long explicit key list in Python, without the Darwin argv length limit."""
import json, runpy, sys
from pathlib import Path
script,pkg,out,keyfile=sys.argv[1:]
keys=json.loads(Path(keyfile).read_text())
if not keys or len(set(keys))!=len(keys):raise RuntimeError("Bad shard assignment")
sys.argv=[script,pkg,out,*keys]
runpy.run_path(script,run_name="__main__")
