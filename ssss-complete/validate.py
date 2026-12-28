import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text());b=json.loads((p/"import-coverage.json").read_text());c=json.loads((p/"local-services.json").read_text());d=json.loads((p/"portable-host.json").read_text())
s=b["coverage"]
rows=json.loads((p/"import-inventory.json").read_text())
optional={"SteamAPI_RegisterCallback","SteamAPI_UnregisterCallback","SteamAPI_RegisterCallResult","SteamAPI_UnregisterCallResult","SteamAPI_RunCallbacks"}
steam={r["name"]:r["status"] for r in rows if r["dll"]=="steam_api.dll"}
checks=[
 ("627 graphics ABI baseline plus new checks",a["checks"]>627 and a["failures"]==0),
 ("42 local service checks",c["checks"]>=42 and c["failures"]==0 and c["steam_adapter"] is False),
 ("502 direct slots",b["iat_slots"]==502 and sum(s.values())==502),
 ("three D3DX and five callback entries",s.get("registered",0)>=407 and s.get("data",0)>=6 and s.get("missing",0)<=76),
 ("only optional callback bookkeeping",len(steam)==18 and all(v==("registered" if k in optional else "authentication_required") for k,v in steam.items())),
 ("13 external Steam entries remain blocked",s.get("authentication_required",0)==13),
 ("portable host and launcher",d["linux_portable_host_linked"] and d["launcher_tests_passed"])
]
for i,(label,ok) in enumerate(checks,1):print(f"[{i}/{len(checks)}] {'PASS' if ok else 'FAIL'} {label}",flush=True)
if not all(x[1] for x in checks):raise SystemExit("Callback/graphics laboratory regression")
