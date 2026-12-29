#!/usr/bin/env python3
"""Only a macOS startup diagnostic: report unavailable instead of aborting.
No successful initialization, license or user identity is fabricated.
"""
from pathlib import Path
import argparse
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("init diagnostic seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(bridge,smoke):
    s=bridge.read_text()
    a='    if(kind!=1){\n        fprintf(stderr,"IMPORT_NOT_READY'
    s=rep(s,a,'''    if(kind!=1){
#ifdef SSSS_STARTUP_SMOKE
        // Real Steamworks returns false when no provider/client is available.
        // This diagnostic exercises only the original program's failure path.
        const char* unavailable=std::getenv("SSSS_PROBE_INIT_UNAVAILABLE");
        if(ssss_crt_returned&&beyond_crt()&&unavailable&&!strcmp(unavailable,"1")&&
           n&&(!strcmp(n,"steam_api.dll!SteamAPI_Init")||!strcmp(n,"STEAM_API.dll!SteamAPI_Init"))){
            uint32_t sp=c->r[R_ESP];
            if(!ssss_bridge_span(sp,4))ssss_bridge_fault("init return slot outside arena",a,sp);
            uint32_t ret=rd32(sp);
            c->r[R_EAX]=0;c->r[R_ESP]=sp+4;c->eip=ret;
            fprintf(stderr,"SSSS_INIT_UNAVAILABLE_RETURN: false, original caller resumes\\n");
            fflush(stderr);return;
        }
#endif
        fprintf(stderr,"IMPORT_NOT_READY''')
    bridge.write_text(s)
    if smoke:
        s=smoke.read_text()
        a='                I.report("post-crt.json",post);recovery.report();return'
        s=rep(s,a,'''                I.report("post-crt.json",post);recovery.report()
                if post["first_blocked_import"].lower()!="steam_api.dll!steamapi_init":
                    raise RuntimeError("Expected init boundary before unavailable probe")
                from unavailable_probe import run_probe
                run_probe(binary,I.EXE,K,O,post)
                return''')
        # smoke.py loads the helper from the same directory, not a global import.
        import shutil
        shutil.copyfile(Path(__file__).resolve().parent/"unavailable_probe.py",smoke.parent/"unavailable_probe.py")
        smoke.write_text(s)
    print("SSSS_INIT_FAILURE_DIAGNOSTIC_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("bridge",type=Path);p.add_argument("--smoke",type=Path);a=p.parse_args();main(a.bridge,a.smoke)
