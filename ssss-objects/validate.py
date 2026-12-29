import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
b=json.loads((p/"import-coverage.json").read_text())
s=b["coverage"]
rows=json.loads((p/"import-inventory.json").read_text())
remaining=[{"dll":r["dll"],"name":r["name"],"status":r["status"]} for r in rows if r["status"] not in ("registered","data")]
report={"direct_imports":502,"coverage":s,"tests":a["checks"],"failures":a["failures"],"remaining":remaining,"gameplay_verified":False,"platform_provider_verified":False,"scope":"classic locale and local stream lifetimes; no native unwinding"}
(p/"remaining-closure.json").write_text(json.dumps(report,indent=2))
print("SSSS_OBJECT_FAMILY_GATE",json.dumps(report),flush=True)
if a["checks"]<=1076 or a["failures"] or s.get("registered",0)<463 or s.get("data",0)<10 or s.get("missing",0)>16 or s.get("authentication_required",0)!=13:
    raise SystemExit("Object family coverage or regression failed")
