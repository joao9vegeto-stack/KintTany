#!/usr/bin/env python3
"""Apply native local diagnostic exports after the consolidated overlays."""
import argparse
from pathlib import Path
H=Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("platform seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    # Resolve the header from the runtime compilation's existing kit root.
    import shutil
    (k/"ssss-platform-native").mkdir(exist_ok=True)
    shutil.copyfile(H/"crash.hpp",k/"ssss-platform-native/crash.hpp")
    p=ROOT/"ssss-host/compat.inc"
    p.write_text(p.read_text()+"\n"+(H/"diagnostic.inc").read_text())
    p=k/"runtime/imports.cpp"
    a="    ssss_callback_abi_init();"
    p.write_text(rep(p.read_text(),a,a+"\n    extern void ssss_platform_diagnostic_init();\n    ssss_platform_diagnostic_init();"))
    p=ROOT/"ssss-host/integrate.py"
    s=p.read_text()
    a='t.name=="SteamAPI_RunCallbacks"'
    s=rep(s,a,a+'||t.name=="SteamAPI_SetMiniDumpComment"||t.name=="SteamAPI_WriteMiniDump"')
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp"
    a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    s=rep(p.read_text(),a,'''    {
        uint32_t p=heap_alloc(128,true);
        CHECK(p);
        if(p){
            wr8(p,'T');wr8(p+1,'e');wr8(p+2,'s');wr8(p+3,'t');wr8(p+4,0);
            invoke(c,"steam_api.dll","SteamAPI_SetMiniDumpComment",{p},ARGC_CDECL);
            wr32(p+16,p+32);wr32(p+32,0xc0000005u);wr32(p+44,IMAGE_BASE);wr32(p+48,0);
            invoke(c,"steam_api.dll","SteamAPI_WriteMiniDump",{0xc0000005u,p+16,77},ARGC_CDECL);
            invoke(c,"steam_api.dll","SteamAPI_WriteMiniDump",{1,0xffffffffu,0},ARGC_CDECL);
            invoke(c,"steam_api.dll","SteamAPI_SetMiniDumpComment",{0},ARGC_CDECL);
            heap_free(p);
        }
        CHECK(ssss_import_class(imports_resolve("steam_api.dll","SteamAPI_Init"))==0);
    }
'''+a)
    p.write_text(s)
    print("SSSS_PLATFORM_DIAGNOSTIC_EXPORTS_APPLIED; initialization unchanged",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path,required=True);main(p.parse_args().kit)
