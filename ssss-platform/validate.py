import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
b=json.loads((p/"import-coverage.json").read_text())
c=json.loads((p/"local-services.json").read_text())
d=json.loads((p/"portable-host.json").read_text())
s=b["coverage"]
checks=[
 ("579 ABI checks preserved",a["checks"]>=579 and a["failures"]==0),
 ("400 imports preserved",s.get("registered",0)>=394 and s.get("data",0)>=6 and s.get("missing",0)<=84),
 ("502 actual slots",b["iat_slots"]==502 and sum(s.values())==502),
 ("external platform dependency unchanged",s.get("authentication_required",0)==18),
 ("local services tests",c["checks"]>=35 and c["failures"]==0 and c["steam_adapter"] is False),
 ("portable host and launcher",d["linux_portable_host_linked"] and d["launcher_tests_passed"])
]
for i,(label,ok) in enumerate(checks,1):print(f"[{i}/{len(checks)}] {'PASS' if ok else 'FAIL'} {label}",flush=True)
if not all(x[1] for x in checks):raise SystemExit("Consolidated validation failed")
