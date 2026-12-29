#!/usr/bin/env python3
import json,os,subprocess
from pathlib import Path
R=Path(os.environ["RUNNER_TEMP"])/"ssss-host"
O=Path("build-ssss-host")
native=json.loads((O/"native-host.json").read_text())
post=json.loads((O/"post-crt.json").read_text())
assert native["native_entries"]>=150512 and native["metal_host_linked"]
assert post["crt_reached"] and post["first_blocked_import"].lower()=="steam_api.dll!steamapi_init"
apps=list((R/"ios-build").rglob("SSSS2iOS.app"))+list((R/"build").rglob("SSSS2iOS.app"))
app=next(a for a in apps if (a/"SSSS2iOS").is_file())
nm=subprocess.check_output(["xcrun","nm",str(app/"SSSS2iOS")],text=True)
symbols=["SSSS_candidate_0089AB90","SSSS_candidate_0089FA20","ssss_checkpoint_try_longjmp",
         "ssss_except3","ssss_except4","ssss_set_dump_comment","ssss_write_dump"]
found={s:s in nm for s in symbols}
assert all(found.values()),found
report={"combined_runtime_linked":True,"native_entries":native["native_entries"],"symbols":found,
        "scoped_checkpoint_callers":2,"full_nonlocal_unwind_verified":False,
        "first_blocked_import":post["first_blocked_import"],"platform_provider_verified":False,
        "gameplay_verified":False,"ipa_distributed":False}
(O/"native-consolidated.json").write_text(json.dumps(report,indent=2))
print("SSSS_NATIVE_CONSOLIDATED",json.dumps(report),flush=True)
