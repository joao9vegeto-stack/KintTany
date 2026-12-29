from pathlib import Path
import argparse
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("lifecycle seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=ROOT/"ssss-host/compat.inc";p.write_text(p.read_text()+"\n"+(H/"shutdown.inc").read_text())
    p=k/"runtime/imports.cpp";a="    ssss_local_utils_init();"
    p.write_text(rep(p.read_text(),a,a+"\n    extern void ssss_local_shutdown_init();\n    ssss_local_shutdown_init();"))
    p=ROOT/"ssss-host/integrate.py";a='||t.name=="SteamUtils"'
    p.write_text(rep(p.read_text(),a,a+'||t.name=="SteamAPI_Shutdown"'))
    p=ROOT/"ssss-host/audit.cpp";a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(p.read_text(),a,'''    {
        uint32_t u=invoke(c,"steam_api.dll","SteamUtils",{},ARGC_CDECL);
        CHECK(u&&heap_owns(u));
        invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
        CHECK(!heap_owns(u));
        invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
        CHECK(!heap_owns(u));
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamAPI_Init"))==0);
        fprintf(stderr,"SSSS_LOCAL_SHUTDOWN_ABI_TESTED\\n");
    }
'''+a))
    p=ROOT/"ssss-seh/validate.py";a='assert s.get("authentication_required",0)==10'
    p.write_text(rep(p.read_text(),a,'assert s.get("authentication_required",0)==9\nassert [r["status"] for r in rows if r["dll"]=="steam_api.dll" and r["name"]=="SteamAPI_Shutdown"]==["registered"]'))
    # Preserve prior recovered entry on Apple; the overlay device-next runs later.
    p=ROOT/"ssss-device-next/prepare.py"
    a='if 0x0043c4e0 not in recovery.known:recovery.recover(0x0043c4e0)'
    p.write_text(rep(p.read_text(),a,a+r'\n    if 0x00416e80 not in recovery.known:recovery.recover(0x00416e80)'))
    print("SSSS_REAL_ASSETS_LIFECYCLE_OVERLAY_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path,required=True);main(p.parse_args().kit)
