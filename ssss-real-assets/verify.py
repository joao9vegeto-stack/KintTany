import json,re
from pathlib import Path
p=Path("build-ssss-host")
assets=json.loads((p/"real-assets.json").read_text())
assert len(assets["files"])==2 and all(x["verified"] for x in assets["files"])
r=json.loads((p/"init-unavailable.json").read_text())
s=(p/"real-startup-init-unavailable.log").read_text(errors="replace")
assert r["crt_reached"] and r["unavailable_returns"] and not r["init_returned_success"]
assert not r["authorized_platform_provider"] and not r["gameplay_verified"]
lines=[l for l in s.splitlines() if 'file: open "' in l or 'file: attrs "' in l or "SSSS_CPK_READ " in l]
report={"real_assets_staged":True,"file_trace_lines":len(lines),"cpk_trace_lines":sum(".cpk" in l.lower() for l in lines),"local_utils_reached":"SSSS_LOCAL_UTILS_READY:" in s,"local_shutdown_reached":"SSSS_LOCAL_SHUTDOWN:" in s,"next_blocked_import":r["next_blocked_import"],"status":r["status"],"exit_code":r["exit_code"],"subsequent_import_calls":r["subsequent_import_calls"],"ipa_ready":False,"gameplay_verified":False,"authorized_platform_provider":False}
(p/"real-assets-native.json").write_text(json.dumps(report,indent=2))
print("SSSS_REAL_ASSETS_NATIVE_RESULT",json.dumps(report),flush=True)
print("Last file operations:",flush=True)
for l in lines[-20:]:print(l[:500],flush=True)
