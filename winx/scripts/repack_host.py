#!/usr/bin/env python3
"""Winx Club: HookLink-style selective rebuild of the native host only.

Rebuilds only the per-game iOS host binary using original IPA embedded ARM64
modules verbatim. Reuses all existing game shaders and the unchanged DmShell.
Does not use Colab, game packages, NXNative rewrite, dmsh_build.py, or Metal
game shader compilation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath

TITLE_ID = "010052002750A000"
FRAMEWORK_NAME = f"DmGame{TITLE_ID}.framework"
ENGINE_PIN = "b526a50b85e4cfa3142c111e1ad491d9fd11f0eb"
SOURCE_RUN_ID = 47330325359


def fail(message: str) -> None:
    raise SystemExit("[Winx2iOS selective host repack] ERROR: " + message)


def log(message: str) -> None:
    print("[Winx2iOS selective host repack] " + message, flush=True)


def run(command, *, cwd: Path | None = None, env=None, capture=False, log_file: Path | None = None):
    command = [str(x) for x in command]
    log("+ " + " ".join(command))
    if log_file:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        with log_file.open("w", encoding="utf-8") as out:
            p = subprocess.run(command, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT, text=True)
        if p.returncode:
            tail = log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-100:]
            fail(f"command failed ({p.returncode}): {' '.join(command)}\n" + "\n".join(tail))
        return p
    p = subprocess.run(command, cwd=cwd, env=env, text=True,
                       stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.PIPE if capture else None)
    if p.returncode:
        detail = ((p.stdout or "") + "\n" + (p.stderr or ""))[-12000:]
        fail(f"command failed ({p.returncode}): {' '.join(command)}\n{detail}")
    return p


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(16 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def copy_zip_member(z: zipfile.ZipFile, info: zipfile.ZipInfo, dest: Path) -> None:
    rel = PurePosixPath(info.filename)
    if rel.is_absolute() or ".." in rel.parts:
        fail("unsafe artifact member: " + info.filename)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with z.open(info) as src, dest.open("wb") as dst:
        shutil.copyfileobj(src, dst, length=16 * 1024 * 1024)


def otool_sections(binary: Path) -> dict[tuple[str, str], dict[str, int]]:
    out = run(["otool", "-l", binary], capture=True).stdout
    lines = out.splitlines()
    found: dict[tuple[str, str], dict[str, int]] = {}
    i = 0
    while i < len(lines):
        if lines[i].strip() != "Section":
            i += 1
            continue
        block = []
        i += 1
        while i < len(lines) and lines[i].strip() not in ("Section",) and not re.match(r"^\s*Load command \d+", lines[i]):
            block.append(lines[i])
            i += 1
        values = {}
        for line in block:
            bits = line.split()
            if len(bits) >= 2 and bits[0] in {"sectname", "segname", "addr", "size", "offset"}:
                values[bits[0]] = bits[1]
        if "sectname" in values and "segname" in values and "size" in values and "offset" in values:
            try:
                found[(values["segname"], values["sectname"])] = {
                    "offset": int(values["offset"], 0),
                    "size": int(values["size"], 0),
                }
            except ValueError:
                fail(f"otool returned invalid section coordinates: {values}")
    return found


def embedded_section_assembly(binary: Path, manifest: dict, output: Path) -> list[str]:
    sections = otool_sections(binary)
    modules = manifest.get("modules")
    if not isinstance(modules, list) or not modules:
        fail("game.manifest.json has no module list")
    required: list[tuple[str, str, bool]] = []
    for module in modules:
        if not isinstance(module, str) or not re.fullmatch(r"[A-Za-z0-9]+", module):
            fail(f"invalid module name in manifest: {module!r}")
        required += [
            ("__TEXT", f"__dm{module}x0", True),
            (f"__DM{module}W", "__img", True),
            ("__TEXT", f"__dm{module}x1", True),
            ("__TEXT", f"__dm{module}x2", False),
        ]
    if int(manifest.get("nro_count", 0) or 0) > 0:
        required += [
            ("__TEXT", "__dm_nro_x0", True),
            ("__DM_NRO_W", "__img", True),
            ("__TEXT", "__dm_nro_x1", True),
            ("__DATA", "__dm_nro_tab", True),
        ]
    jit = ("__TEXT", "__dm_jit")
    if jit in sections:
        required.append((jit[0], jit[1], True))

    selected = []
    for seg, sect, mandatory in required:
        entry = sections.get((seg, sect))
        if entry is None or entry["size"] <= 0:
            if mandatory:
                fail(f"source framework lacks embedded module section {seg},{sect}")
            continue
        if entry["offset"] < 0 or entry["offset"] + entry["size"] > binary.stat().st_size:
            fail(f"embedded section {seg},{sect} runs past the source framework binary")
        if (seg, sect) != ("__DATA", "__dm_nro_tab") and entry["size"] % 0x4000:
            fail(f"embedded code section {seg},{sect} is not 16 KiB aligned")
        selected.append((seg, sect, entry["offset"], entry["size"]))

    output.parent.mkdir(parents=True, exist_ok=True)
    quoted = str(binary.resolve()).replace("\\", "\\\\").replace('"', '\\"')
    lines = ["// Extracted from the installed IPA; guest module bytes are not rebuilt."]
    for seg, sect, offset, size in selected:
        lines += [f".section {seg},{sect}"]
        lines += [".p2align 3" if (seg, sect) == ("__DATA", "__dm_nro_tab") else ".p2align 14"]
        lines += [f'.incbin "{quoted}", 0x{offset:x}, 0x{size:x}']
        if (seg, sect) != ("__DATA", "__dm_nro_tab"):
            lines.append(".p2align 14")
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    rw_segments = sorted({seg for seg, sect, _, _ in selected if seg.startswith("__DM") and sect == "__img"})
    return [f"-Wl,-segprot,{seg},rw,rw" for seg in rw_segments]


def extract_entitlements(executable: Path, output: Path) -> dict:
    p = subprocess.run(["codesign", "-d", "--entitlements", ":-", executable],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    raw = p.stdout + "\n" + p.stderr
    start, end = raw.find("<?xml"), raw.rfind("</plist>")
    if p.returncode != 0 or start < 0 or end < 0:
        fail("could not extract the existing app entitlements; refusing to lose the Increased Memory Limit capability")
    xml = raw[start:end + len("</plist>")]
    try:
        ent = plistlib.loads(xml.encode("utf-8"))
    except Exception as e:
        fail(f"the source app entitlements are not valid plist XML: {e}")
    if ent.get("com.apple.developer.kernel.increased-memory-limit") is not True:
        fail("source IPA does not carry Increased Memory Limit; refusing to package a lower-memory replacement")
    output.write_bytes(plistlib.dumps(ent, fmt=plistlib.FMT_XML, sort_keys=False))
    return ent



import tempfile
from launcher_settings import configure_launcher
from runtime_tuning import apply_runtime_tuning
from build_shared import load_builder

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source-ipa",type=Path,required=True)
    ap.add_argument("--source-report",type=Path,required=True)
    ap.add_argument("--nx2apple-root",type=Path,required=True)
    ap.add_argument("--workspace",type=Path,required=True)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    if sys.platform!="darwin": fail("macOS required")
    nx=args.nx2apple_root.resolve()
    engine=nx/"engine"; ios=engine/"dm/ios"; host=engine/"dm/host"
    original=args.source_ipa.resolve()
    old_report=json.loads(args.source_report.read_text())
    if (old_report.get("project"),old_report.get("title_id"),old_report.get("github_sha"),old_report.get("package_version"),old_report.get("shader_chain"))!=("Winx2iOS",TITLE_ID,"b3b3d7e9841f36088b6b78b85898dae42e4eaec8","v65536","0724088d3779"):
        fail("source report identity mismatch")
    if original.stat().st_size!=old_report["ipa_size_bytes"] or sha256(original)!=old_report["ipa_sha256"]:
        fail("source IPA integrity mismatch")
    if (nx/".upstream-ref").read_text().strip()!=ENGINE_PIN: fail("engine pin mismatch")
    output=args.output.resolve(); output.mkdir(parents=True,exist_ok=True)
    canonical=args.workspace.resolve()/"profile"
    if not (canonical/TITLE_ID/"game.tsv").is_file(): fail("original canonical profile missing")
    icon=args.workspace.resolve()/"extract/v65536/icon.jpg"
    if not icon.is_file(): icon=args.workspace.resolve()/"extract/v0/icon.jpg"
    if not icon.is_file(): fail("original game icon missing")
    with tempfile.TemporaryDirectory(prefix="winx-host-repack-") as temp:
        work=Path(temp); stage=work/"stage"; stage.mkdir()
        run(["ditto","-x","-k",original,stage])
        app=stage/"Payload/DmShell.app"; fw=app/"Frameworks"/FRAMEWORK_NAME
        old_binary=fw/FRAMEWORK_NAME.removesuffix(".framework")
        manifest_file=fw/"game.manifest.json"
        manifest=json.loads(manifest_file.read_text())
        if manifest.get("title_id","").upper()!=TITLE_ID or manifest.get("framework")!=FRAMEWORK_NAME or manifest.get("loader")!="FH" or sorted(manifest.get("modules",[]))!=["main","sdk","subsdk0"]:
            fail("source framework identity mismatch")
        profile=fw/"profile.tsv"
        old_info=plistlib.loads((app/"Info.plist").read_bytes())
        entitlements=work/"DmShell.entitlements"
        extract_entitlements(app/old_info["CFBundleExecutable"],entitlements)
        old_sections=otool_sections(old_binary)
        original_shader=old_report["shader_payload"]
        old_shader=fw/"msl/b-0724088d3779.img"
        old_shader_sha=sha256(old_shader)
        if old_shader.stat().st_size!=original_shader["size_bytes"] or old_shader_sha!=original_shader["sha256"]:
            fail("source Metal payload mismatch")
        env=os.environ.copy()
        fw_info=plistlib.loads((fw/"Info.plist").read_bytes())
        env.update({"GAME":TITLE_ID,"DM_GAME":TITLE_ID,"DM_GAMES_DIR":str(canonical),"DM_GAMES_FIRST":"1","DM_BUNDLE_ID":fw_info["CFBundleIdentifier"],"DM_DISPLAY_NAME":old_report["game"],"DM_APP_VERSION":str(fw_info.get("CFBundleShortVersionString","1.0.1")),"DM_TEAM_ID":"0000000000","DM_SHOW_FPS":"1","DM_LANG":"en-US","MSL_SDK":"iphoneos","GFXAPI":"nvn"})
        os.environ["DM_GAMES_DIR"]=str(canonical); os.environ["DM_GAMES_FIRST"]="1"
        builder,_,_,_=load_builder(engine)
        logs=work/"logs"; logs.mkdir()
        builder.chain_header(sys.executable,engine,env,logs)
        if builder.chain_of(engine)!=old_report["shader_chain"]: fail("shader chain mismatch; no full build fallback")
        apply_runtime_tuning(engine)
        gen=ios/"Gen"; shutil.rmtree(gen,ignore_errors=True)
        (gen/"dm").mkdir(parents=True); (gen/"framework/dm").mkdir(parents=True)
        segment_flags=embedded_section_assembly(old_binary,manifest,gen/"embed.S")
        if len(segment_flags)!=3: fail("expected three embedded guest modules")
        shutil.copytree(fw/"dm",gen/"framework/dm",dirs_exist_ok=True)
        shutil.copy2(manifest_file,gen/"framework/game.manifest.json")
        shutil.copy2(profile,gen/"framework/profile.tsv")
        conf=subprocess.run([sys.executable,str(ios/"tools/gen_build.py"),str(host),str(gen)],
                            cwd=ios,env=env,text=True,capture_output=True)
        if conf.returncode:fail("gen_build.py failed:\n"+conf.stdout[-8000:]+"\n"+conf.stderr[-10000:])
        if "HEADER_SEARCH_PATHS =" not in conf.stdout or "OTHER_CFLAGS =" not in conf.stdout:
            fail("gen_build.py missed mandatory iOS host compile flags")
        header=host/"gen"/TITLE_ID/"game_profile.h"
        if not header.is_file():fail("iOS native host game_profile.h not generated")
        # The pinned framework project globally pre-includes this generated
        # ObjC namespace header (and links with exported_symbols.txt). The
        # normal build_ipa.sh generates BOTH before xcodegen. Reproduce its
        # exact host-only step here; skipping it causes bridging-header failure.
        namespace=subprocess.run([
            sys.executable,str(ios/"tools/gen_objc_namespace.py"),
            "--print-tag","--game",TITLE_ID,
            "--framework-name",old_binary.name,
            "--header",str(gen/"framework/objc_namespace.h"),
            "--exports",str(gen/"framework/exported_symbols.txt"),
            str(host),str(engine/"dm/gfx"),
            str(ios/"Sources"),str(ios/"framework"),
        ],cwd=ios,env=env,text=True,capture_output=True)
        if namespace.returncode:
            fail("Framework ObjC namespace generation failed:\n"+
                 namespace.stdout[-4000:]+"\n"+namespace.stderr[-6000:])
        ns_tag=namespace.stdout.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]+",ns_tag):
            fail("Framework namespace generator emitted invalid tag: "+repr(ns_tag))
        for path in (gen/"framework/objc_namespace.h",
                     gen/"framework/exported_symbols.txt"):
            if not path.is_file() or path.stat().st_size<32:
                fail("Framework namespace generator did not produce "+str(path))
        log("Generated DmShellGame ObjC namespace and export symbols: "+ns_tag)
        (gen/"dm.xcconfig").write_text(conf.stdout.rstrip()+
           "\nDM_NS_TAG = "+ns_tag+
           "\nOTHER_LDFLAGS = $(inherited) $(DM_FRAMEWORKS) "+
           " ".join(segment_flags)+"\n")
        (gen/"framework.xcconfig").write_text("OTHER_LDFLAGS = $(inherited) "+" ".join(segment_flags)+"\n")
        (gen/"Assets.xcassets").mkdir()
        (gen/"Assets.xcassets/Contents.json").write_text(json.dumps({"info":{"author":"xcode","version":1}})+"\n")

        run(["xcodegen","generate","-q","--spec","project-framework.yml"],cwd=ios,env=env)
        products=work/"products";objects=work/"objects"
        products.mkdir();objects.mkdir()
        log("Xcode: ONLY DmShellGame native host framework, not shaders/game modules/Shell")
        run([
           "xcodebuild","-project",ios/"DmIOS.xcodeproj",
           "-target","DmShellGame","-configuration","Release",
           "-sdk","iphoneos","-arch","arm64",
           "PRODUCT_NAME="+old_binary.name,
           "PRODUCT_BUNDLE_IDENTIFIER="+str(fw_info.get("CFBundleIdentifier","org.nxnative."+TITLE_ID.lower())),
           "MARKETING_VERSION="+str(fw_info.get("CFBundleShortVersionString","1.4.1")),
           "CURRENT_PROJECT_VERSION="+str(fw_info.get("CFBundleVersion","1")),
           "SYMROOT="+str(products),"OBJROOT="+str(objects),
           "DM_NS_TAG="+ns_tag,
           "CODE_SIGNING_ALLOWED=NO","CODE_SIGNING_REQUIRED=NO","CODE_SIGN_IDENTITY=","build"
        ],cwd=ios,env=env,log_file=output/"host-build.log")
        built=products/"Release-iphoneos"/FRAMEWORK_NAME/old_binary.name
        if not built.is_file():
            candidates=list((products/"Release-iphoneos").glob("*.framework/"+old_binary.name))
            if len(candidates)!=1:fail("host-only Xcode did not emit the expected framework executable")
            built=candidates[0]
        new_secs=otool_sections(built)
        for section in old_sections:
            if section[1].startswith("__dm") or section[0].startswith("__DM"):
                if section not in new_secs:fail(f"lost embedded guest section {section}")
                if new_secs[section]["size"]!=old_sections[section]["size"]:
                    fail(f"guest module bytes changed size in native-host-only rebuild: {section}")
        old_asm=embedded_section_assembly(old_binary,manifest,work/"verify-old.S")
        new_asm=embedded_section_assembly(built,manifest,work/"verify-new.S")
        if old_asm!=new_asm:fail("embedded segment protection inventory changed")
        # Compare every embedded guest section byte for byte, not just sizes.
        with old_binary.open("rb") as a, built.open("rb") as b:
            for k,v in old_sections.items():
                if not (k[1].startswith("__dm") or k[0].startswith("__DM")):
                    continue
                nb=new_secs[k]
                a.seek(v["offset"]);b.seek(nb["offset"])
                todo=v["size"]
                while todo:
                    n=min(todo,8*1024*1024)
                    if a.read(n)!=b.read(n):fail(f"rewritten ARM64 game code changed: {k}")
                    todo-=n

        launcher=fw/"dm/launcher.json"
        launcher.write_text(json.dumps(configure_launcher(json.loads(launcher.read_text())),ensure_ascii=False,indent=2)+"\n")
        shutil.copy2(built,old_binary)
        run(["xattr","-cr",fw])
        run(["codesign","--force","--sign","-","--timestamp=none",fw])
        # Rebuild only the lightweight Shell for its original icon. Game framework and Metal payload are copied in.
        shell_dir=work/"shell"; shell_dd=work/"shell-dd"
        shell_env=dict(env, SHELL_DIR=str(shell_dir), DM_SHELL_FRAMEWORKS=str(fw), DM_SHELL_PACKAGE=str(nx/"frontend-ios"), DM_ENGINE_DIR=str(engine), DM_SHELL_NAME="Winx Club", DM_SHELL_ICON=str(icon), DM_BUNDLE_ID=old_info["CFBundleIdentifier"], DM_APP_VERSION=old_info["CFBundleShortVersionString"], DM_XCODE_DERIVED_DATA=str(shell_dd), FONT_PY=sys.executable, STD_FONT="/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
        run(["bash",nx/"frontend-ios/Shell/build_shell.sh","--build"],cwd=nx,env=shell_env,log_file=output/"shell-build.log")
        app=shell_dd/"Build/Products/Release-iphoneos/DmShell.app"
        fw=app/"Frameworks"/FRAMEWORK_NAME
        primary=plistlib.loads((app/"Info.plist").read_bytes()).get("CFBundleIcons",{}).get("CFBundlePrimaryIcon",{})
        if primary.get("CFBundleIconName")!="AppIcon" or not primary.get("CFBundleIconFiles") or not (app/"Assets.car").is_file(): fail("original icon not registered")
        if not any((app/(name+suffix)).is_file() for name in primary["CFBundleIconFiles"] for suffix in (".png","@2x.png","@3x.png","")): fail("primary icon image missing")
        if sha256(fw/"msl/b-0724088d3779.img")!=old_shader_sha: fail("Shell changed game shaders")
        if otool_sections(fw/old_binary.name)!=otool_sections(old_binary): fail("Shell changed host section layout")
        for framework in (app/"Frameworks").glob("*.framework"):
            run(["xattr","-cr",framework]); run(["codesign","--force","--sign","-","--timestamp=none",framework])
        run(["xattr","-cr",app])
        run(["codesign","--force","--sign","-","--entitlements",entitlements,"--timestamp=none",app])
        run(["codesign","--verify","--deep","--strict",app])
        ipa=output/"Winx2iOS-WinxClub.ipa"
        run([sys.executable,engine/"dm/ios/tools/pack_ipa.py",ipa,"--no-reuse","Payload/DmShell.app="+str(app)],cwd=engine,env=env)
        with zipfile.ZipFile(ipa) as z:
            prefix="Payload/DmShell.app/Frameworks/"+FRAMEWORK_NAME+"/"
            cfg=json.loads(z.read(prefix+"dm/launcher.json"))
            assert {r["env"]:r["default"] for r in cfg["settings"]}["DM_PRESENT_INTERVAL"]=="display"
            h=hashlib.sha256()
            with z.open(prefix+"msl/b-0724088d3779.img") as stream:
                for block in iter(lambda:stream.read(8<<20),b""): h.update(block)
            if h.hexdigest()!=old_shader_sha: fail("repacked shader SHA mismatch")
            if z.testzip() is not None: fail("IPA CRC error")
        report=dict(old_report,github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],ipa=ipa.name,ipa_size_bytes=ipa.stat().st_size,ipa_sha256=sha256(ipa),source_run_id=SOURCE_RUN_ID,method="selective native host relink + Shell icon repack",host_recompiled=True,shared_shell_recompiled=True,game_shaders_recompiled=False,guest_modules_rewritten=False,guest_sections_byte_verified=True,app_icon={"source_sha256":sha256(icon),"original_game_control_icon":True,"primary_icon_files":primary["CFBundleIconFiles"],"verified_in_ipa":True},winx_runtime_revision="storage-guard-display-cap-v1")
        (output/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        log("REPACK COMPLETE: original ARM64 sections and compiled game Metal payload verified.")
if __name__=="__main__":
    main()
