#!/usr/bin/env python3
"""Repack the device-tested 60 FPS IPA, preserving native frame-step code and shaders."""
import argparse, hashlib, json, os, subprocess, tempfile, zipfile, plistlib
from pathlib import Path
from presentation_settings import configure, selftest as settings_selftest
from xcx_fps_patch import sections

TITLE="0100453019AA8000"
SOURCE_RUN=47754721987
SOURCE_SHA="e68c9cf7e011f8a2c172250166ed7dd9081277eb"
FRAMEWORK="DmGame"+TITLE+".framework"

def require(ok,message):
    if not ok: raise RuntimeError(message)
def sha(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def run(*args,cwd=None):
    subprocess.run([str(x) for x in args],cwd=cwd,check=True)
def selftest():
    settings_selftest()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--selftest",action="store_true")
    a=p.parse_args()
    if a.selftest: selftest(); return
    require(a.source and a.output,"missing source/output")
    source=a.source.resolve(); output=a.output.resolve(); output.mkdir(parents=True,exist_ok=True)
    report=json.loads((source/"build-report.json").read_text())
    for k,v in {"project":"XCXDE2iOS","title_id":TITLE,"package_version":"v196608","github_sha":SOURCE_SHA,"shader_chain":"0724088d3779","framework":FRAMEWORK,"graphics":"nvn"}.items():
        require(report.get(k)==v,"source report mismatch: "+k)
    ipa=source/report["ipa"]
    require(ipa.stat().st_size==report["ipa_size_bytes"] and sha(ipa)==report["ipa_sha256"],"source IPA checksum mismatch")
    out=output/"XCXDE2iOS-XenobladeXDE.ipa"
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        run("/usr/bin/unzip","-q",ipa,"-d",root)
        apps=list((root/"Payload").glob("*.app"))
        require(len(apps)==1,"wrong app count")
        app=apps[0]; fw=app/"Frameworks"/FRAMEWORK
        manifest=json.loads((fw/"game.manifest.json").read_text())
        require(manifest["title_id"].upper()==TITLE and manifest["framework"]==FRAMEWORK,"framework identity")
        exe=fw/manifest["framework_executable"]
        require(exe.is_file(),"missing framework executable")
        for item in report["shader_payload"]["files"]:
            asset=fw/item["path"]
            require(asset.stat().st_size==item["bytes"] and sha(asset)==item["sha256"],"shader asset checksum: "+str(asset))
        launcher=fw/"dm/launcher.json"
        before=sha(launcher)
        previous=json.loads(launcher.read_text())
        updated=configure(previous)
        launcher.write_text(json.dumps(updated,ensure_ascii=False,indent=2)+"\n")
        fixup=fw/"dm/main.fixups.tsv"
        fixup_before=sha(fixup)
        require("FPS_STATE_OFF" in fixup.read_text() and report.get("fps_repack",{}).get("sites"),"source lacks verified native FPS patch")
        def embedded_hashes():
            data=exe.read_bytes()
            secs=sections(data)
            chosen={k:hashlib.sha256(data[o:o+n]).hexdigest() for k,(o,n) in secs.items() if (k[0]=="__TEXT" and (k[1]=="__text" or k[1].startswith("__dm"))) or k[0].startswith("__DM")}
            require(("__TEXT","__dmmainx0") in chosen and ("__TEXT","__dmmainx1") in chosen,"missing signed game code")
            return chosen
        code_before=embedded_hashes()
        # Preserve original app entitlement dictionary. Only nested framework/app signatures change.
        ent=output/"source-entitlements.plist"
        result=subprocess.run(["/usr/bin/codesign","-d","--entitlements",":-",str(app)],capture_output=True,check=True)
        entitlements=plistlib.loads(result.stdout)
        require("com.apple.developer.kernel.increased-memory-limit" in entitlements,"source entitlements missing")
        ent.write_bytes(result.stdout)
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none",fw)
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
        run("/usr/bin/codesign","--verify","--deep","--strict",app)
        ent.unlink()
        for item in report["shader_payload"]["files"]:
            require(sha(fw/item["path"])==item["sha256"],"shader bytes changed")
        require(embedded_hashes()==code_before,"native code or embedded game data changed")
        require(sha(fixup)==fixup_before,"frame-step fixups changed")
        if out.exists():out.unlink()
        run("/usr/bin/zip","-qry",out,".",cwd=root)
        prefix="Payload/"+app.name+"/"
        app_exe=plistlib.loads((app/"Info.plist").read_bytes())["CFBundleExecutable"]
        allowed={prefix+str(launcher.relative_to(app)),prefix+str(exe.relative_to(app)),prefix+app_exe}
        with zipfile.ZipFile(ipa) as old,zipfile.ZipFile(out) as new:
            def protected(z):
                return {n:(z.getinfo(n).file_size,z.getinfo(n).CRC) for n in z.namelist() if not n.endswith("/") and n not in allowed and "/_CodeSignature/" not in n}
            require(protected(old)==protected(new),"unexpected changed resources")
            require(new.testzip() is None,"repack CRC failed")
            require(json.loads(new.read(prefix+str(launcher.relative_to(app))))==updated,"launcher verification failed")
            require(hashlib.sha256(new.read(prefix+str(fixup.relative_to(app)))).hexdigest()==fixup_before,"frame-step fixups verification failed")
        report.update({"source_run":SOURCE_RUN,"source_commit":SOURCE_SHA,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa":out.name,"ipa_size_bytes":out.stat().st_size,"ipa_sha256":sha(out),"repack":True,"recompiled_game_framework":False,"recompiled_shaders":False,"restored_romfs":False ,"presentation_repack":{"defaults":{"DM_FPS_HOLD":"off","DM_PRESENT_SNAP":"1","DM_PRESENT_DRAIN":"1"},"source_launcher_sha256":before,"embedded_code_unchanged":True,"runtime_validation":"pending device test"},"runtime_validation":"pending device test"})
        report["fps_repack"]["runtime_validation"]="60 fps observed on device; presentation recovery pending"
        (output/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print("REPACK COMPLETE:",out,report["ipa_sha256"],flush=True)
if __name__=="__main__":main()
