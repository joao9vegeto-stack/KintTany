#!/usr/bin/env python3
"""Repair actual depthless PSO failures, then repack the working app.
No rewrite, split, shell build, or full shader build. Existing signed resources
and the original game-data manifest are retained. Restore verified workspace
and external RomFS only because the framework builder validates that input.
"""
import argparse, hashlib, json, os, plistlib, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
import build_shared as bs
from depth_backport import apply, RUNTIME, ENTRY
TITLE=bs.TITLE_ID
SOURCE_RUN=47734240226
SOURCE_SHA="c30f68aeaebe84c208ea058285bbd68cf746821a"
CHAIN="0724088d3779"
KEYS=("ea03859aff92a03e","5a3b05be28995277")
FW="DmGame"+TITLE+".framework"
UPSTREAM="10fc6ef2a1c36230a817bcbc4e33b45e3c1563e1"

def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def digest(path):
    with path.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def h(b): return hashlib.sha256(b).hexdigest()
def run(*args,cwd=None,env=None):
    bs.run(args,cwd=cwd,env=env)

def compile_variants(engine,work,ios,env):
    import shader_lib
    entry=engine/"dm/gfx/tools/dmsh_entry.py"
    header=engine/"dm/gfx/nvn/dmsh_chain.h"
    runtime=engine/"dm/gfx/nvn/nvn_mtl.m"
    orig_entry,orig_header=entry.read_bytes(),header.read_bytes()
    patched_runtime=apply(runtime.read_text(),RUNTIME)
    temp=work/"depth-repair"
    temp.mkdir(exist_ok=False)
    partial=temp/"ios"
    penv=dict(env,IOSOUT=str(partial),DMSH_TARGETS="ios",DMSH_IOS_PULL="0",J="2",DMSH_PROCS="0")
    try:
        entry.write_text(apply(orig_entry.decode(),ENTRY))
        run(sys.executable,engine/"dm/gfx/tools/dmsh_chain.py","--header",cwd=engine,env=penv)
        variant_chain=subprocess.check_output([sys.executable,str(engine/"dm/gfx/tools/dmsh_chain.py")],cwd=engine,env=penv,text=True).strip()
        require(variant_chain!=CHAIN,"variant chain unchanged")
        run(sys.executable,engine/"dm/gfx/tools/own_compilers.py",work/"shader/pkg",temp/"cache",*KEYS,cwd=engine,env=penv)
    finally:
        entry.write_bytes(orig_entry); header.write_bytes(orig_header)
    runtime.write_text(patched_runtime)
    old_image=ios/f"b-{CHAIN}.img"
    old_view=shader_lib.view(old_image)
    new_view=shader_lib.view(partial/f"b-{variant_chain}.img")
    files={p.name:p for p in old_view.iterdir()}
    replacements={}
    audit={}
    for key in KEYS:
        js=key+"_b.json"; side=key+"_bx.metallib"
        original=json.loads((old_view/js).read_bytes())
        new=json.loads((new_view/js).read_bytes())
        require(new.get("entry_u_depth") is True and new.get("entry_u_side") is True and new.get("entry_u")=="main0_u",f"no depth-gated side variant {key}")
        for k in ("key","stage","bindings","raster","c1","drv_reads","entry","entry_u_alpha","entry_u_logic","alpha","logic"):
            # A depth-only fragment may acquire a new typed entry; previously
            # available alpha/logic operations and all base ABI metadata must survive.
            if k.startswith("entry_u_") and not original.get(k): continue
            require(original.get(k)==new.get(k),f"variant ABI mismatch {key}: {k}")
        require(new["stage"]=="ps","wrong shader stage")
        payload=(new_view/side).read_bytes()
        require(payload[:4]==b"MTLB","invalid Metal library "+side)
        for k in ("entry_u","entry_u_side","entry_u_alpha","entry_u_logic","entry_u_depth"):
            if k in new: original[k]=new[k]
        replacements[js]=(json.dumps(original,ensure_ascii=False,separators=(",",":"))+"\n").encode()
        replacements[side]=payload
        audit[key]={"side_library":side,"sha256":h(payload),"reflection_sha256":h(replacements[js]),"variant_chain":variant_chain}
    output=temp/"repacked.img"
    shader_lib.write({**files,**replacements},str(output))
    final_view=shader_lib.view(output)
    require({p.name for p in final_view.iterdir()}==set(files)|set(replacements),"shader image entry inventory mismatch")
    for name,path in files.items():
        if name not in replacements: require(path.read_bytes()==(final_view/name).read_bytes(),"untouched shader changed: "+name)
    for name,expected in replacements.items(): require((final_view/name).read_bytes()==expected,"replacement verification failed: "+name)
    os.replace(output,old_image)
    print("Depth-only shader update verified:",json.dumps(audit),flush=True)
    return audit

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--nx2apple-root",type=Path,required=True)
    p.add_argument("--prepared-json",type=Path,required=True)
    p.add_argument("--source",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    nx=a.nx2apple_root.resolve(); engine=nx/"engine"
    prepared=json.loads(a.prepared_json.read_text()); work=Path(prepared["work_dir"]).resolve()
    output=a.output.resolve(); output.mkdir(parents=True,exist_ok=True)
    source=a.source.resolve()
    report=json.loads((source/"build-report.json").read_text())
    require(report["github_sha"]==SOURCE_SHA and report["run_id"]==str(SOURCE_RUN) and report["title_id"]==TITLE,"wrong source IPA report")
    require(report["translation"]==json.loads((work/"xenox-linux-prep.json").read_text())["translation"],"translation differs")
    if prepared.get("provisional"):
        os.environ.update(DM_GAMES_DIR=str(work/"profile"),DM_GAMES_FIRST="1")
    builder,gp,nacp,_=bs.load_builder(engine)
    profile,version,romfs,patched,prep=bs.validate_workspace(prepared,work,nx,builder,gp)
    env=builder.tool_env()
    env.update(DM_GAME=TITLE,DM_ROOT=str(work),WORK=str(work/"tmp"),IOS_PULL="1",DM_GAMES_DIR=str(work/"profile"),DM_GAMES_FIRST="1")
    (work/"tmp").mkdir(exist_ok=True)
    xlate=engine/"dm/gfx/tools/dmsh_xlate_bin/dmsh_xlate"
    builder.check_prereqs(env,xlate,mac=False)
    require(builder.chain_of(engine)==CHAIN,"original shader chain mismatch")
    ios=bs.reuse_proven_nvn_shaders(source,work,profile,prepared,CHAIN)
    audit=compile_variants(engine,work,ios,env)
    require(builder.chain_of(engine)==CHAIN,"original generator was not restored")
    control=builder.languages_control(version)
    icon=next((x for x in (version/"icon.jpg",work/"extract/v0/icon.jpg") if x.is_file()),None)
    require(icon is not None,"source icon missing")
    fw_root=output/"frameworks"; fw_root.mkdir()
    (work/"ipa").mkdir(exist_ok=True)
    benv=dict(env,GAME=TITLE,W=str(work/"ipa"),PATCHED=str(patched),ROMFS=str(romfs),MSL_IOS=str(ios),
              GFXAPI="nvn",FONT_PY=sys.executable,DM_DISPLAY_NAME=nacp.name(control) or report["game"],
              DM_APP_VERSION=nacp.version(version/"control.nacp"),DM_BUNDLE_ID=f"org.nxnative.{TITLE.lower()}",
              DM_XCODE_DERIVED_DATA=str(work/"xcode-depth-derived"),DM_TEAM_ID="0000000000",
              DM_LANG=report["selected_language"],CONTROL=str(control),AOC="",DM_COPY_ROMFS="NO",DM_PSO_GPUS="none",
              DM_SHOW_FPS="1",DM_FRAMEWORK_ONLY=str(fw_root),DM_ICON=str(icon),DM_RENDER_SCALE="1.0")
    run("bash",engine/"dm/ios/tools/build_ipa.sh",cwd=engine,env=benv)
    rebuilt=fw_root/FW
    ipa=source/report["ipa"]
    require(digest(ipa)==report["ipa_sha256"],"original IPA checksum")
    out=output/"XCXDE2iOS-XenobladeXDE.ipa"
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        run("/usr/bin/unzip","-q",ipa,"-d",root)
        apps=list((root/"Payload").glob("*.app")); require(len(apps)==1,"wrong app count")
        app=apps[0]; fw=app/"Frameworks"/FW
        m=json.loads((fw/"game.manifest.json").read_text())
        nm=json.loads((rebuilt/"game.manifest.json").read_text())
        for k in ("title_id","framework","framework_executable","chain","modules","image_marker"):
            require(m[k]==nm[k],"rebuilt framework ABI mismatch: "+k)
        for name in ["profile.tsv","dm/shader_map.tsv","dm/c1_full.tsv","dm/cb_extent.tsv"]+[f"dm/{mod}.fixups.tsv" for mod in m["modules"]]:
            require((fw/name).read_bytes()==(rebuilt/name).read_bytes(),"game resource changed: "+name)
        exe=fw/m["framework_executable"]
        before=digest(exe)
        shutil.copyfile(rebuilt/m["framework_executable"],exe)
        require(digest(exe)!=before,"runtime was not rebuilt")
        require(b"XCX depth-gated fragment" in exe.read_bytes(),"runtime backport marker missing")
        image=fw/"msl"/f"b-{CHAIN}.img"
        require(digest(image)==report["shader_payload"]["sha256"],"original Metal image mismatch")
        shutil.copyfile(ios/image.name,image)
        item={"path":str(image.relative_to(fw)),"bytes":image.stat().st_size,"sha256":digest(image)}
        ent=output/"source-entitlements.plist"
        result=subprocess.run(["/usr/bin/codesign","-d","--entitlements",":-",str(app)],capture_output=True,check=True)
        require("com.apple.developer.kernel.increased-memory-limit" in plistlib.loads(result.stdout),"entitlement missing")
        ent.write_bytes(result.stdout)
        run("/usr/bin/xattr","-cr",app)
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none",fw)
        run("/usr/bin/codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
        run("/usr/bin/codesign","--verify","--deep","--strict",app)
        ent.unlink()
        if out.exists():out.unlink()
        run("/usr/bin/zip","-qry",out,".",cwd=root)
        prefix="Payload/"+app.name+"/"
        app_exe=plistlib.loads((app/"Info.plist").read_bytes())["CFBundleExecutable"]
        allowed={prefix+str(exe.relative_to(app)),prefix+str(image.relative_to(app)),prefix+app_exe}
        with zipfile.ZipFile(ipa) as old,zipfile.ZipFile(out) as new:
            def protected(z):
                return {n:(z.getinfo(n).file_size,z.getinfo(n).CRC) for n in z.namelist() if not n.endswith("/") and n not in allowed and "/_CodeSignature/" not in n}
            require(protected(old)==protected(new),"unexpected original IPA resource changes")
            require(new.testzip() is None,"repacked IPA CRC failure")
        report["shader_payload"].update(size_bytes=item["bytes"],sha256=item["sha256"],files=[item],verified_in_ipa=True)
        report.update(source_run=SOURCE_RUN,source_commit=SOURCE_SHA,github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],
                      ipa=out.name,ipa_size_bytes=out.stat().st_size,ipa_sha256=digest(out),repack=True,recompiled_game_framework=True,
                      recompiled_shaders=True,recompiled_shader_keys=list(KEYS),full_shader_recompile=False,restored_romfs=True,
                      reused_compiled_shaders=True,depth_backport={"upstream":UPSTREAM,"variants":audit,"runtime_sha256":digest(exe),"runtime_validation":"pending iPhone test"})
        (output/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print("DEPTH REPAIR REPACK COMPLETE:",out,report["ipa_sha256"],flush=True)
if __name__=="__main__": main()
