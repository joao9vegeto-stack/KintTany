import json
from pathlib import Path
p=Path("build-ssss-host")
r=json.loads((p/"init-unavailable.json").read_text())
s=(p/"real-startup-init-unavailable.log").read_text(errors="replace")
assert "SSSS_LOCAL_UTILS_READY:" in s,"Original executable did not reach local adapter"
assert r["crt_reached"] and r["unavailable_returns"] and not r["init_returned_success"]
assert not r["authorized_platform_provider"] and not r["gameplay_verified"]
assert r["next_blocked_import"]!="steam_api.dll!SteamUtils","Previous boundary recurred"
report={"original_reached_local_utils":True,"previous_boundary_passed":True,"next_blocked_import":r["next_blocked_import"],"status":r["status"],"subsequent_import_calls":r["subsequent_import_calls"],"ipa_ready":False,"gameplay_verified":False,"authorized_platform_provider":False}
(p/"local-utils-native.json").write_text(json.dumps(report,indent=2))
print("SSSS_LOCAL_UTILS_NATIVE_RESULT",json.dumps(report),flush=True)
