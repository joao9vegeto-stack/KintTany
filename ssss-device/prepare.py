#!/usr/bin/env python3
"""Private device diagnostic overlay only. Does not change the playable release gate."""
import json, os, sys, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
R=Path(os.environ["RUNNER_TEMP"])
def replace(s,old,new):
    if s.count(old)!=1:raise RuntimeError("Diagnostic overlay anchor changed: "+old[:100])
    return s.replace(old,new,1)
def abi():
    with zipfile.ZipFile(R/"ssss-host/cfg.zip") as z:
        info=z.getinfo("cpu.h")
        if not 0<info.file_size<4*1024**2:raise RuntimeError("CPU header size outside bound")
        (R/"ssss-jump-check/cpu.h").write_bytes(z.read(info))
def overlay():
    p=ROOT/"ssss-host/host_bridge.cpp"
    s=p.read_text()
    s=replace(s,'        fprintf(stderr,"IMPORT_NOT_READY %s\\n",n?n:"unknown");fflush(stderr);',
              '''        fprintf(stderr,"IMPORT_NOT_READY %s\\\\n",n?n:"unknown");
#ifndef SSSS_STARTUP_SMOKE
        fprintf(stderr,"SSSS_DEVICE_IMPORT_BOUNDARY: %s; no platform substitution; gameplay blocked\\\\n",n?n:"unknown");
        if(gm_valid(c->r[R_ESP],4))fprintf(stderr,"[device-boundary] guest_return=%08x\\\\n",rd32(c->r[R_ESP]));
#endif
        fflush(stderr);'''.replace("\\\\n","\\n"))
    p.write_text(s)
    p=ROOT/"ssss-host/package.py"
    s=p.read_text()
    s=replace(s,'DEST="1fau3z_7HCgGU_zQo7X0u3NnhWM0CHqCq"','DEST="1KnPbpTI2BH2ZAQ-e_qnPSQEQdfRPQKni"')
    s=replace(s,'SSSS2iOS-runtime.pending','SSSS2iOS-device-diagnostic.pending')
    s=replace(s,'SSSS2iOS-runtime-{','SSSS2iOS-device-diagnostic-{')
    s=replace(s,'info["CFBundleDisplayName"]="Saint Seiya"','info["CFBundleDisplayName"]="SSSS Diagnóstico"\n    info["SSSSDiagnosticOnly"]=True')
    s=replace(s,'"original_game_files_included":False,"gameplay_verified":False','"diagnostic_only":True,"known_platform_blocker":True,"original_game_files_included":False,"gameplay_verified":False')
    p.write_text(s)
    compile(s,str(p),"exec")
    print("SSSS_DIAGNOSTIC_OVERLAY_OK; release gate unchanged; no Steam emulation",flush=True)
if __name__=="__main__":{"abi":abi,"overlay":overlay}[sys.argv[1]]()
