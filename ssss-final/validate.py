import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
b=json.loads((p/"import-coverage.json").read_text())
s=b["coverage"];rows=json.loads((p/"import-inventory.json").read_text())
remaining=[r for r in rows if r["status"] not in ("registered","data")]
report={"direct_imports":502,"coverage":s,"remaining":remaining,"synthetic_checks":a["checks"],"gameplay_verified":False,"native_unwind_verified":False}
(p/"final-runtime-closure.json").write_text(json.dumps(report,indent=2))
print("SSSS_FINAL_RUNTIME_GATE",json.dumps(report),flush=True)
if a["failures"] or a["checks"]<=1076 or s.get("registered",0)<471 or s.get("data",0)<10 or s.get("missing",0)>8 or s.get("authentication_required",0)!=13:
    raise SystemExit("Consolidated runtime regression")
