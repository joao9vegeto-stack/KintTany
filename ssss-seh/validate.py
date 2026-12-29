import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
b=json.loads((p/"import-coverage.json").read_text())
rows=json.loads((p/"import-inventory.json").read_text())
s=b["coverage"]
assert len(rows)==502 and sum(s.values())==502 and a["failures"]==0
assert s.get("registered",0)>=479 and s.get("data",0)==10 and s.get("missing",0)<=2
assert s.get("authentication_required",0)==11
for name in ("_except_handler3","_except_handler4_common"):
    assert [r["status"] for r in rows if r["dll"]=="msvcr100.dll" and r["name"]==name]==["registered"]
report={"checks":a["checks"],"coverage":s,"seh3_seh4_cleanup_registered":True,
        "positive_filter_native_catch_transfer":False,"resume_execution_native":False,
        "authorized_platform_provider":False,"gameplay_verified":False}
(p/"seh-integration.json").write_text(json.dumps(report,indent=2))
print("SSSS_VC10_SEH_GATE_OK",json.dumps(report),flush=True)
