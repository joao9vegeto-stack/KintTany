#!/usr/bin/env python3
"""Validate reports independently of the ordered, pinned source patches."""
import json
from pathlib import Path
root = Path("build-ssss-host")
def load(name):
    return json.loads((root / name).read_text())
abi = load("compat-abi.json")
report = load("import-coverage.json")
portable = load("portable-host.json")
c = report["coverage"]
checks = [
    ("ABI checks >= 435", abi["checks"] >= 435),
    ("ABI failures == 0", abi["failures"] == 0),
    ("IAT slots == 502", report["iat_slots"] == 502 and sum(c.values()) == 502),
    ("registered >= 364", c.get("registered", 0) >= 364),
    ("data >= 6", c.get("data", 0) >= 6),
    ("missing <= 114", c.get("missing", 0) <= 114),
    ("authentication remains explicit", c.get("authentication_required", 0) == 18),
    ("portable host linked", portable["linux_portable_host_linked"] is True),
    ("launcher tests passed", portable["launcher_tests_passed"] is True),
]
for label, passed in checks:
    print(("PASS " if passed else "FAIL ") + label, flush=True)
if not all(passed for _, passed in checks):
    raise SystemExit("Integrated STL regression floor failed; no IPA publication.")
print("SSSS_INTEGRATED_ABI_GATE_OK", flush=True)
