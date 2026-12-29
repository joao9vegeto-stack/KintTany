#!/usr/bin/env python3
"""Private test build, not a playable release. No positive Steam result."""
from pathlib import Path
H=Path(__file__).resolve().parent.parent/"ssss-host"
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("device-next seam changed: "+a[:100])
    return s.replace(a,b,1)
p=H/"unavailable_probe.py";s=p.read_text()
s=rep(s,'    result["unresolved_native_target_observed"]=bool(missing)','    result["unresolved_native_target_observed"]=bool(missing)\n    result["unresolved_native_target"]=missing.group(1) if missing else None')
s=s.replace('raise RuntimeError("No observed unavailable return")','raise RuntimeError("No observed unavailable return")\n    return result')
p.write_text(s)
p=H/"smoke.py";s=p.read_text()
s=rep(s,"    recovery.recover(0x004a7f10)","    recovery.recover(0x004a7f10)\n    if 0x0043c4e0 not in recovery.known:recovery.recover(0x0043c4e0)")
s=rep(s,"                run_probe(binary,I.EXE,K,O,post)\n                return",'''                observed=run_probe(binary,I.EXE,K,O,post)
                shutil.copyfile(O/"real-startup-init-unavailable.log",O/f"real-startup-unavailable-{attempt:02d}.log")
                shutil.copyfile(O/"init-unavailable.json",O/f"init-unavailable-{attempt:02d}.json")
                if observed["status"]=="unresolved_native_target":
                    if attempt>=8:raise RuntimeError("Recovery budget exhausted; no IPA")
                    recovery.recover(int(observed["unresolved_native_target"],16))
                    continue
                return''')
s=s.replace('        recovery.recover(int(match.group(1),16))\nif __name__','        recovery.recover(int(match.group(1),16))\n    raise RuntimeError("Native startup recovery budget exhausted")\nif __name__')
p.write_text(s)
p=H/"host_bridge.cpp";s=p.read_text()
a='        fprintf(stderr,"IMPORT_NOT_READY %s\\n",n?n:"unknown");'
s=rep(s,a,'''#ifndef SSSS_STARTUP_SMOKE
        // There is no Steam provider in this host. Report the documented
        // unavailable result, not successful initialization or ownership.
        // The unchanged original executable decides how to handle failure.
        if(n&&(!strcmp(n,"steam_api.dll!SteamAPI_Init")||!strcmp(n,"STEAM_API.dll!SteamAPI_Init"))){
            uint32_t sp=c->r[R_ESP];
            if(!ssss_bridge_span(sp,4))ssss_bridge_fault("init return slot outside arena",a,sp);
            uint32_t ret=rd32(sp);
            c->r[R_EAX]=0;c->r[R_ESP]=sp+4;c->eip=ret;
            fprintf(stderr,"SSSS_DEVICE_INIT_UNAVAILABLE: false, original caller resumes\\n");
            fflush(stderr);return;
        }
        fprintf(stderr,"SSSS_DEVICE_IMPORT_BOUNDARY: %s; provider unavailable\\n",n?n:"unknown");
#endif
'''+a)
p.write_text(s)
p=H/"package.py";s=p.read_text()
s=rep(s,'DEST="1fau3z_7HCgGU_zQo7X0u3NnhWM0CHqCq"','DEST="1ekVtvSEDpqMe9cPncm7-TcdGo1CTZ_AT"')
s=rep(s,'SSSS2iOS-runtime-{','SSSS2iOS-graphics-test-{')
s=s.replace('SSSS2iOS-runtime.pending','SSSS2iOS-graphics-test.pending')
s=rep(s,'info["CFBundleDisplayName"]="Saint Seiya"','info["CFBundleDisplayName"]="SSSS Teste"\n    info["SSSSDiagnosticOnly"]=True')
s=rep(s,'"original_game_files_included":False,"gameplay_verified":False','"diagnostic_only":True,"original_game_files_included":False,"gameplay_verified":False')
p.write_text(s)
for n in ("unavailable_probe.py","smoke.py","package.py"):
    p=H/n;compile(p.read_text(),str(p),"exec")
print("SSSS_PRIVATE_GRAPHICS_TEST_OVERLAY_READY; release gate unchanged",flush=True)
