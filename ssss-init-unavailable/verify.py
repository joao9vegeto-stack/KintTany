import json
from pathlib import Path
p=Path("build-ssss-host")
base=json.loads((p/"post-crt.json").read_text())
r=json.loads((p/"init-unavailable.json").read_text())
assert base["first_blocked_import"].lower()=="steam_api.dll!steamapi_init"
assert r["crt_reached"] and r["unavailable_returns"]>=1
assert not r["init_returned_success"] and not r["authorized_platform_provider"] and not r["gameplay_verified"]
assert r["ios_archive_sha256"]==base["ios_archive_sha256"]
print("SSSS_INIT_UNAVAILABLE_OBSERVED",json.dumps(r),flush=True)
