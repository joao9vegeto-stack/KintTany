#!/usr/bin/env python3
import json
from pathlib import Path
p=Path("build-ssss-host")
def load(n):return json.loads((p/n).read_text())
a=load("compat-abi.json");b=load("import-coverage.json");c=load("local-services.json");d=load("portable-host.json")
s=b["coverage"];rows=load("import-inventory.json")
optional={"SteamAPI_RegisterCallback","SteamAPI_UnregisterCallback","SteamAPI_RegisterCallResult","SteamAPI_UnregisterCallResult","SteamAPI_RunCallbacks"}
steam={r["name"]:r["status"] for r in rows if r["dll"]=="steam_api.dll"}
checks=[("1010 baseline checks plus local C++ tests",a["checks"]>1010 and a["failures"]==0),
("42 local checks",c["checks"]>=42 and c["failures"]==0),
("502 import slots",b["iat_slots"]==502 and sum(s.values())==502),
("local C++ ABI coverage",s.get("registered",0)>=445 and s.get("data",0)>=7 and s.get("missing",0)<=37),
("platform boundary unchanged",len(steam)==18 and all(v==("registered" if k in optional else "authentication_required") for k,v in steam.items())),
("portable host and launcher",d["linux_portable_host_linked"] and d["launcher_tests_passed"])]
for i,(label,ok) in enumerate(checks,1):print(f"[{i}/{len(checks)}] {'PASS' if ok else 'FAIL'} {label}",flush=True)
if not all(ok for _,ok in checks):raise SystemExit("Consolidated family ABI gate failed")
