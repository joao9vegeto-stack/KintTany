import json
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"compat-abi.json").read_text())
b=json.loads((p/"import-coverage.json").read_text())
rows=json.loads((p/"import-inventory.json").read_text())
s=b["coverage"]
registered={"SteamAPI_RegisterCallback","SteamAPI_UnregisterCallback","SteamAPI_RegisterCallResult",
            "SteamAPI_UnregisterCallResult","SteamAPI_RunCallbacks","SteamAPI_SetMiniDumpComment","SteamAPI_WriteMiniDump"}
steam={r["name"]:r["status"] for r in rows if r["dll"]=="steam_api.dll"}
assert len(rows)==502 and sum(s.values())==502
assert a["failures"]==0 and a["checks"]>1076
assert s.get("registered",0)>=477 and s.get("data",0)==10 and s.get("missing",0)<=4
assert s.get("authentication_required",0)==11
assert len(steam)==18 and all(v==("registered" if n in registered else "authentication_required") for n,v in steam.items())
assert steam["SteamAPI_Init"]=="authentication_required"
report={"checks":a["checks"],"coverage":s,"local_diagnostic_exports":2,
        "callback_bookkeeping_exports":5,"authorized_platform_provider":False,
        "gameplay_verified":False,"ipa_ready":False}
(p/"platform-native.json").write_text(json.dumps(report,indent=2))
print("SSSS_PLATFORM_NATIVE_GATE_OK",json.dumps(report),flush=True)
