#!/usr/bin/env python3
"""Rebuild only the Route C iOS shell around an existing Bananza framework.
Never call the game builder, NSO rewriter or shader translator.
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from kleo2ios_game_icon import prepare, install
from repack_ipa_ios26 import read_entitlements, run

TITLE = "040074A01BF12000"
CHAIN = "89f44f9b6bb0"
ROOT = "Payload/DmShell.app"
FW = f"Frameworks/DmGame{TITLE}.framework"
PROFILES = {
    "ios26-6g": {"mem_reserve": "0x180000000", "mem_alias": "0x10000000",
                 "mem_stack": "0x10000000", "app_pool": "0x150000000"},
    "full-9g": {"mem_reserve": "0x270000000", "mem_alias": "0x10000000",
                "mem_stack": "0x10000000", "app_pool": "0x240000000"},
}
EXT = "com.apple.developer.kernel.extended-virtual-addressing"

def digest(stream):
    h = hashlib.sha256()
    for data in iter(lambda: stream.read(8*1024*1024), b""):
        h.update(data)
    return h.hexdigest()

def protected(path):
    return (path.startswith("msl/") or path.startswith("dm/") and
            (path.endswith(".tsv") or path.endswith(".img") or path.endswith(".metallib")))

def hashes(z, prefix):
    out = {}
    for name in z.namelist():
        if name.startswith(prefix) and not name.endswith("/") and protected(name[len(prefix):]):
            with z.open(name) as f:
                out[name[len(prefix):]] = digest(f)
    if not any(n.startswith("msl/") for n in out) or "dm/shader_map.tsv" not in out:
        raise ValueError("missing original shaders/map")
    return out

def patch_profile(path, preset):
    text = path.read_text()
    for key, val in PROFILES[preset].items():
        text, n = re.subn(r"(?m)^"+key+r"([ \t]+)0x[0-9a-fA-F]+([ \t]*)$",
                         lambda m: key+m[1]+val+m[2], text)
        if n != 1:
            raise ValueError("missing/duplicate memory key "+key)
    path.write_text(text)
    p = {k:int(v,0) for k,v in PROFILES[preset].items()}
    if p["mem_reserve"]-0x10000000-p["mem_alias"]-p["mem_stack"] != p["app_pool"]:
        raise ValueError("bad memory partition")

def patch_launcher(path):
    data=json.loads(path.read_text())
    if str(data.get("game","")).upper()!=TITLE or data.get("schema",1)!=1:
        raise ValueError("wrong launcher profile")
    rows=data["settings"]
    changes={}
    # Handheld is known to reduce GPU load on Bananza (#924); no claim it
    # resolves the guest allocator failure. Existing saved preferences win.
    defaults={"DM_OPMODE":"0", "DM_PSO_PREBUILD":"0", "DM_SHOW_FPS":"1",
              "DM_PRESENT_UPSCALE":"off"}
    for row in rows:
        key=row["env"]
        if key not in defaults: continue
        value=defaults[key]
        if row["kind"]=="choice" and value not in [x[0] for x in row["options"]]:
            raise ValueError("unsupported choice "+key)
        if row["kind"]=="toggle" and value not in [row.get("on","1"),row.get("off","0")]:
            raise ValueError("unsupported toggle "+key)
        changes[key]={"before":row["default"],"after":value}
        row["default"]=value
    if "DM_PSO_PREBUILD" not in changes:
        rows.append(dict(env="DM_PSO_PREBUILD",kind="toggle",section="Performance",
                         label="Prepare all pipelines before play",
                         note="Optional. Off starts sooner and retains existing pipeline archives.",
                         default="0",on="1",off="0"))
        changes["DM_PSO_PREBUILD"]={"before":None,"after":"0"}
    if "DM_OPMODE" not in changes:
        rows.append(dict(env="DM_OPMODE",kind="choice",section="Performance",
                         label="Console mode",note="Handheld reduces the graphics tier.",
                         default="0",options=[["0","Handheld"],["1","Docked"]]))
        changes["DM_OPMODE"]={"before":None,"after":"0"}
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    return changes

def patch_theme(nx):
    p=nx/"frontend-ios/Sources/ShellUI/ShellStyle.swift"
    s=p.read_text()
    swaps={
      "Color(red: 0.055, green: 0.055, blue: 0.06)":"Color(red: 0.08, green: 0.055, blue: 0.035)",
      "Color(red: 0.10, green: 0.10, blue: 0.11)":"Color(red: 0.17, green: 0.105, blue: 0.055)",
      "Color(red: 1, green: 0.94, blue: 0.84)":"Color(red: 1, green: 0.79, blue: 0.20)",
      "Color(red: 0.25, green: 0.84, blue: 0.47)":"Color(red: 0.42, green: 0.80, blue: 0.28)",
    }
    for old,new in swaps.items():
        if s.count(old)!=1: raise ValueError("unexpected shell style source")
        s=s.replace(old,new)
    p.write_text(s)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=Path,required=True)
    ap.add_argument("--nx",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--profile",choices=PROFILES,default="ios26-6g")
    a=ap.parse_args()
    nx=a.nx.resolve(); out=a.out.resolve(); src=a.source.resolve()
    out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(src) as z:
        names=z.namelist()
        if len(names)!=len(set(names)) or any(n.startswith("/") or ".." in Path(n).parts for n in names):
            raise ValueError("unsafe source ZIP")
        prefix=f"{ROOT}/{FW}/"
        m=json.loads(z.read(prefix+"game.manifest.json"))
        if str(m.get("title_id","")).upper()!=TITLE or m.get("chain")!=CHAIN or str(m.get("package_version"))!="v458752":
            raise ValueError("source is not exact tested Bananza v458752 / "+CHAIN+": "+str(m))
        before=hashes(z,prefix)
        ex=m["framework_executable"]
        if Path(ex).name!=ex: raise ValueError("unsafe executable")
        with z.open(prefix+ex) as f: executable_before=digest(f)
    work=out/"source"; work.mkdir()
    run(["ditto","-x","-k",str(src),str(work)])
    old=work/ROOT
    framework=old/FW
    ent=out/"original.entitlements"
    read_entitlements(old/"DmShell",ent)
    entitlements=plistlib.loads(ent.read_bytes())
    if a.profile=="full-9g" and entitlements.get(EXT)!=True:
        raise ValueError("9.75 GiB reservation requires a genuinely provisioned Extended Virtual Addressing entitlement; original IPA lacks it")
    def member(k):
        rel=Path(m[k])
        if rel.is_absolute() or ".." in rel.parts: raise ValueError("unsafe manifest path")
        return framework/rel
    patch_profile(member("profile"),a.profile)
    changes=patch_launcher(member("launcher"))
    # Build just the shell. Keep the original framework and all protected game resources.
    patch_theme(nx)
    shell=out/"shell-project"
    env=dict(os.environ,SHELL_DIR=str(shell),DM_SHELL_FRAMEWORKS=str(framework),
             DM_SHELL_PACKAGE=str(nx/"frontend-ios"),DM_SHELL_NAME="Donkey Kong Bananza",
             DM_BUNDLE_ID=plistlib.loads((old/"Info.plist").read_bytes())["CFBundleIdentifier"],
             DM_APP_VERSION="1.1",DM_TEAM_ID="0000000000",FONT_PY=os.sys.executable,
             STD_FONT="/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    shell.mkdir()
    subprocess.run(["bash",str(nx/"engine/dm/ios/tools/build_shell.sh"),"--build"],
                   cwd=nx/"engine",env=env,check=True)
    app=shell/"dd/Build/Products/Release-iphoneos/DmShell.app"
    if not (app/"DmShell").is_file(): raise ValueError("shell build did not produce app")
    target=app/FW
    if target.exists(): shutil.rmtree(target)
    shutil.copytree(framework,target,symlinks=True)
    # Install original Nintendo art using exact title ID, no generic fallback.
    art=out/"official-square.jpg"
    icon=prepare(art)
    icon_entries=install(app,art)
    pl=app/"Info.plist"; info=plistlib.loads(pl.read_bytes())
    info["CFBundleDisplayName"]="Donkey Kong Bananza"
    pl.write_bytes(plistlib.dumps(info))
    # Nested framework needs resealing because of launcher/profile resource edits.
    run(["xattr","-cr",str(app)])
    run(["codesign","--force","--sign","-","--timestamp=none",str(target)])
    run(["codesign","--force","--sign","-","--timestamp=none","--entitlements",str(ent),str(app)])
    run(["codesign","--verify","--deep","--strict",str(app)])
    read_entitlements(app/"DmShell",out/"final.entitlements")
    if plistlib.loads((out/"final.entitlements").read_bytes()) != entitlements:
        raise ValueError("entitlements changed")
    # A signature may change Mach-O bytes; compare actual embedded guest sections.
    from symbolicate_ios_crash import parse_macho_sections
    def guest_sections(p):
        sections=parse_macho_sections(p)
        # Support the exact parser's return shape, fail closed otherwise.
        if isinstance(sections,tuple): sections=sections[-1]
        if not isinstance(sections,dict): raise ValueError("unrecognized Mach-O section parser")
        result={}
        with p.open("rb") as f:
            for key,s in sections.items():
                if s["name"].startswith("__dm") or s["segment"].startswith("__DM"):
                    f.seek(s["file_offset"])
                    h=hashlib.sha256(); remaining=s["size"]
                    while remaining:
                        b=f.read(min(8*1024*1024,remaining))
                        if not b: raise ValueError("short Mach-O section")
                        h.update(b); remaining-=len(b)
                    result[str(key)]=h.hexdigest()
        if not any("__dmmainx0" in k for k in result): raise ValueError("missing guest text")
        return result
    if guest_sections(framework/ex)!=guest_sections(target/ex):
        raise ValueError("guest code or data sections changed")
    output=out/"DonkeyKongBananza-Kleo2iOS.ipa"
    run([os.sys.executable,str(nx/"engine/dm/ios/tools/pack_ipa.py"),str(output),
         "--no-reuse",f"Payload/DmShell.app={app}"],cwd=nx/"engine")
    with zipfile.ZipFile(output) as z:
        if hashes(z,prefix)!=before: raise ValueError("game shader/map SHA-256 changed")
        if z.testzip(): raise ValueError("IPA CRC validation failed")
        for n,h in icon_entries.items():
            with z.open(ROOT+"/"+n) as f:
                if digest(f)!=h: raise ValueError("icon not retained in IPA")
    report=dict(title_id=TITLE,shader_chain=CHAIN,profile=a.profile,
                shader_libraries_recompiled=False,shader_resources_verified=len(before),
                guest_sections_preserved=True,original_framework_sha256=executable_before,
                launcher_changes=changes,icon=icon,source_ipa=str(src),ipa_size=output.stat().st_size,
                crash_fixed=False,device_validation_required=True)
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
