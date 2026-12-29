import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text());b=json.loads((p/"import-coverage.json").read_text());s=b["coverage"]
if a["failures"] or s.get("registered",0)<473 or s.get("data",0)<10 or s.get("missing",0)>6 or s.get("authentication_required",0)!=13:
    raise SystemExit("RTTI name closure gate failed")
print("SSSS_RTTI_NAMES_GATE_OK",a["checks"],s,flush=True)
