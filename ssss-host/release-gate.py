#!/usr/bin/env python3
"""Never schedule a release on synthetic ABI coverage alone."""
import json,os
from pathlib import Path
p=Path("build-ssss-host")
a=json.loads((p/"import-coverage.json").read_text())["coverage"]
ct=json.loads((p/"ctab-tests.json").read_text())
if ct["failures"] or ct["checks"]<16:raise SystemExit("CTAB parser tests failed")
# The current build has no verified independent authorized platform provider,
# and its only native execution milestone is CRT initialization. This is an
# explicit release hold, not a failure of the synthetic tests.
reasons=["no verified authorized standalone platform provider","no end-to-end menu/gameplay test"]
if a.get("missing",0):reasons.append(f'{a["missing"]} conventional imports still unimplemented')
if a.get("authentication_required",0):reasons.append(f'{a["authentication_required"]} external platform imports unresolved')
report={"ipa_ready":False,"native_probe_ready":True,"coverage":a,"ctab_parser_verified":True,"reasons":reasons,"gameplay_verified":False}
(p/"release-readiness.json").write_text(json.dumps(report,indent=2))
with open(os.environ["GITHUB_OUTPUT"],"a") as f:f.write("ipa_ready=false\nnative_probe_ready=true\n")
print("IPA HELD:",json.dumps(report),flush=True)
