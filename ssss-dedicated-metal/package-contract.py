#!/usr/bin/env python3
"""Keep the dedicated package chain isolated from shared legacy workflows."""
from pathlib import Path
import shutil,sys,tempfile,textwrap
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
BASE=HERE/"package-base.py"
DEST="1K8p81RQjfFmkUcTHde3gBcx7nywhx2BZ"
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("package contract seam changed: "+a[:130])
    return s.replace(a,b,1)
def patch(p,a,b):
    s=rep(p.read_text(),a,b);p.write_text(s);compile(s,str(p),"exec")
def finalize(p):
    s=p.read_text()
    s=rep(s,'DEST="1aVLuBl0aik8u69zCysDlw4BsWK2TU2rb"',f'DEST="{DEST}"')
    s=rep(s,"SSSS2iOS-device-fidelity.pending","SSSS2iOS-runtime.pending")
    s=rep(s,"SSSS2iOS-device-fidelity-{","SSSS2iOS-experimental-{")
    a='    native=json.loads((O/"native-host.json").read_text())'
    s=rep(s,a,'''    visual=json.loads((O/"visual-review-gate.json").read_text())
    if visual.get("private_experimental_allowed") is not True or visual.get("commit")!=os.environ.get("GITHUB_SHA") or visual.get("run_id")!=os.environ.get("GITHUB_RUN_ID"):
        raise RuntimeError("Exact private experimental gate missing")
    if visual.get("archive_sha256")!=sha(R/"libssss_aot.a"):
        raise RuntimeError("Visual evidence archive identity mismatch")
'''+a)
    s=rep(s,'    info["SSSSBuildCommit"]=os.environ.get("GITHUB_SHA","local")','''    info["SSSSBuildCommit"]=os.environ.get("GITHUB_SHA","local")
    info["SSSSExperimentalBuild"]=True
    info["SSSSVisualFidelityApproved"]=visual.get("visual_fidelity_approved") is True''')
    s=rep(s,'"original_game_files_included":False,"gameplay_verified":False','"original_game_files_included":False,"experimental":True,"visual_fidelity_approved":visual.get("visual_fidelity_approved") is True,"capture_sha256":visual["capture_sha256"],"gameplay_verified":False')
    s=rep(s,'    if any(p.get("type") in {"anyone","domain"} for p in perms):raise RuntimeError("Destination is not private")','    if not perms or any(p.get("type")!="user" for p in perms):raise RuntimeError("Destination is not private")')
    for required in ('gate.get("private_test_allowed")','gate.get("actual_gpu_validation")','changing_nonblack_d3d9_frames_verified','diagnostic_only','Refusing to overwrite previously completed IPA'):
        if required not in s:raise RuntimeError("Prior package safeguard lost: "+required)
    compile(s,str(p),"exec");p.write_text(s)
    print("SSSS_DEDICATED_EXPERIMENTAL_PACKAGE_READY",flush=True)
def self_test():
    # Execute the exact package-only blocks from the same six overlay scripts
    # on a disposable copy. Fail Linux before allocating a Mac on any drift.
    chain=[
        ("ssss-device-next/prepare.py",'p=H/"package.py";s=p.read_text()','p.write_text(s)'),
        ("ssss-asset-ipa/prepare.py",'p=ROOT/"ssss-host/package.py";s=p.read_text()','p.write_text(s);compile(s,str(p),"exec")'),
        ("ssss-metal-sm3/prepare.py",'p=ROOT/"ssss-host/package.py";s=p.read_text()','p.write_text(s);compile(s,str(p),"exec")'),
        ("ssss-first-frame/prepare.py",'p=ROOT/"ssss-host/package.py";s=p.read_text()','p.write_text(s)'),
        ("ssss-metal-validation/prepare.py",'p=ROOT/"ssss-host/package.py"','\'\'\'+a)'),
        ("ssss-dedicated-metal/prepare.py",'p=ROOT/"ssss-host/package.py";s=p.read_text()','p.write_text(s);compile(s,str(p),"exec")'),
    ]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);h=root/"ssss-host";h.mkdir();p=h/"package.py";shutil.copyfile(BASE,p)
        for name,start,end in chain:
            lines=(ROOT/name).read_text().splitlines()
            matches=[i for i,line in enumerate(lines) if line.strip()==start]
            if len(matches)!=1:raise RuntimeError("Package block start changed: "+name)
            i=matches[0]
            j=next(k for k in range(i,len(lines)) if lines[k].strip()==end)
            # Multiline literals are intentionally at column zero, so remove
            # only the outer indentation from Python statements, not strings.
            indent=len(lines[i])-len(lines[i].lstrip())
            block="\n".join(line[indent:] if line.startswith(" "*indent) else line for line in lines[i:j+1])
            # Dedenting lines inside multiline patch literals would alter their
            # inserted content. Use a synthetic function block instead.
            if indent:
                block="def _apply():\n"+"\n".join(lines[i:j+1])+"\n_apply()"
            else:block="\n".join(lines[i:j+1])
            exec(compile(block,name,"exec"),{"ROOT":root,"H":h,"rep":rep,"patch":patch})
            compile(p.read_text(),str(p),"exec")
            print("Package chain OK:",name,flush=True)
        finalize(p)
    print("SSSS_FULL_PACKAGE_CHAIN_OK",flush=True)
if __name__=="__main__":
    mode=sys.argv[1]
    p=ROOT/"ssss-host/package.py"
    if mode=="restore":
        compile(BASE.read_text(),str(BASE),"exec");shutil.copyfile(BASE,p)
        print("SSSS_PINNED_PACKAGE_BASE_RESTORED",flush=True)
    elif mode=="finalize":finalize(p)
    elif mode=="self-test":self_test()
    else:raise SystemExit("Unknown package contract mode")
