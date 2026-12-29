import json
from pathlib import Path
p=Path("build-ssss-host")
r=json.loads((p/"init-unavailable.json").read_text())
a=json.loads((p/"native-recovery.json").read_text())
assert r["crt_reached"] and r["unavailable_returns"] and not r["init_returned_success"]
assert not r["authorized_platform_provider"] and not r["gameplay_verified"]
assert r["status"]!="unresolved_native_target" and not r["unresolved_native_target_observed"]
assert any(x["seed"]=="0043c4e0" and x["compiled"]>0 for x in a["rounds"])
print("SSSS_GRAPHICS_TEST_DEVICE_GATE",json.dumps({"known_native_target_recovered":True,
    "native_entries":a["native_entries"],"diagnostic_only":True,"last_status":r["status"],
    "gameplay_verified":False,"platform_provider_verified":False}),flush=True)
