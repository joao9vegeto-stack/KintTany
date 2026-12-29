#!/usr/bin/env python3
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("utility seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=ROOT/"ssss-host/compat.inc";p.write_text(p.read_text()+"\n"+(H/"utils.inc").read_text())
    p=k/"runtime/imports.cpp";a="    ssss_platform_diagnostic_init();"
    p.write_text(rep(p.read_text(),a,a+"\n    extern void ssss_local_utils_init();\n    ssss_local_utils_init();"))
    p=ROOT/"ssss-host/integrate.py";a='t.name=="SteamAPI_WriteMiniDump"'
    p.write_text(rep(p.read_text(),a,a+'||t.name=="SteamUtils"'))
    p=ROOT/"ssss-host/audit.cpp";a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(p.read_text(),a,(H/"test.inc").read_text()+a))
    p=ROOT/"ssss-seh/validate.py";a='assert s.get("authentication_required",0)==11'
    p.write_text(rep(p.read_text(),a,'assert s.get("authentication_required",0)==10\nassert [r["status"] for r in rows if r["dll"]=="steam_api.dll" and r["name"]=="SteamUtils"]==["registered"]'))
    print("SSSS_LOCAL_UTILS_OVERLAY_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=Path);main(p.parse_args().kit)
