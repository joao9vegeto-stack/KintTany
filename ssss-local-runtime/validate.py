import json,runpy
from pathlib import Path
runpy.run_path("ssss-complete/validate.py",run_name="__main__")
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
c=json.loads((p/"import-coverage.json").read_text())["coverage"]
if a["checks"]<=691 or a["failures"] or c.get("registered",0)<411 or c.get("data",0)<6 or c.get("missing",0)>72:
    raise SystemExit("Local runtime ABI/import regression")
print("SSSS_LOCAL_RUNTIME_GATE_OK",a["checks"],c,flush=True)
