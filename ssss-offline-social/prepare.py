from pathlib import Path
import argparse
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Offline social seam changed: "+a[:100])
    return s.replace(a,b,1)
def patch(p,a,b):p.write_text(rep(p.read_text(),a,b))
def main(k):
    p=ROOT/"ssss-host/compat.inc";a="static void ssss_local_shutdown(X86*c){"
    patch(p,a,(H/"social.inc").read_text()+"\n"+a+"\n    ssss_social_reset();")
    a="    ssss_local_shutdown_init();"
    patch(k/"runtime/imports.cpp",a,a+"\n    extern void ssss_local_social_init();\n    ssss_local_social_init();")
    p=ROOT/"ssss-host/integrate.py";a='||t.name=="SteamAPI_Shutdown"'
    patch(p,a,a+'||t.name=="SteamFriends"')
    p=ROOT/"ssss-host/audit.cpp";a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    patch(p,a,(H/"abi.inc").read_text()+"\n"+a)
    p=ROOT/"ssss-seh/validate.py";a='assert s.get("authentication_required",0)==9'
    patch(p,a,'assert s.get("authentication_required",0)==8\nassert [r["status"] for r in rows if r["dll"]=="steam_api.dll" and r["name"]=="SteamFriends"]==["registered"]')
    # Preserve all four newly observed AOT targets; edit local overlay only.
    p=ROOT/"ssss-aot-closure/discover.py"
    patch(p,"0x004f44c0,0x004e8c40)","0x004f44c0,0x004e8c40,0x008833e0,0x004e8d50,0x009e18f0,0x009df790)")
    p=ROOT/"ssss-aot-closure/test.py"
    patch(p,"self.assertEqual(len(OBSERVED),11);self.assertEqual(len(set(OBSERVED)),11)","self.assertEqual(len(OBSERVED),15);self.assertEqual(len(set(OBSERVED)),15)")
    print("SSSS_LOCAL_SOCIAL_OVERLAY_APPLIED: provider and authorization unchanged",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=Path);main(p.parse_args().kit)
