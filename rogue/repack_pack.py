from __future__ import annotations
import argparse, hashlib, json, os, plistlib, shutil, subprocess, tempfile, zipfile, re
from pathlib import Path, PurePosixPath
from decimal import Decimal, InvalidOperation, localcontext

TITLE = "010044700DEB0001"
PREFIX = "Payload/DmIOS.app/"
CHUNK = 16 * 1024 * 1024
PRESETS = {
    "stable30": {"DM_FRAME_MODE":"1", "DM_FPS_TARGET":"30", "DM_FRAMEGEN":"0", "DM_DYNAMIC_RESOLUTION":"1",
                 "DM_UPSCALER":"metalfx", "DM_RT_COMP":"auto", "DM_SHOW_FPS":"1",
                 "DM_HOOKLINK_X3_CHAIN":"0", "DM_NVN_WS_MB":"4800"},
    "balanced30fg": {"DM_FRAME_MODE":"2", "DM_FPS_TARGET":"30", "DM_FRAMEGEN":"1", "DM_FRAMEGEN_SCALE":"0.75",
                      "DM_DYNAMIC_RESOLUTION":"1", "DM_UPSCALER":"metalfx",
                      "DM_RT_COMP":"auto", "DM_SHOW_FPS":"1",
                 "DM_HOOKLINK_X3_CHAIN":"0", "DM_NVN_WS_MB":"4800"},
    "native60": {"DM_FRAME_MODE":"0", "DM_FPS_TARGET":"60", "DM_FRAMEGEN":"0",
                 "DM_DYNAMIC_RESOLUTION":"1", "DM_UPSCALER":"metalfx",
                 "DM_RT_COMP":"auto", "DM_SHOW_FPS":"1",
                 "DM_HOOKLINK_X3_CHAIN":"0", "DM_NVN_WS_MB":"4800"}
}

def fail(message):
    raise SystemExit("[Rogue2iOS repack] " + message)

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for part in iter(lambda: f.read(CHUNK), b""):
            h.update(part)
    return h.hexdigest()

def audit(z):
    names = z.namelist()
    if len(names) != len(set(names)):
        fail("duplicate ZIP member names")
    required = [PREFIX+"Info.plist", PREFIX+"DmIOS", PREFIX+"romfs.id"]
    if any(name not in names for name in required):
        fail("incomplete or wrong DmIOS IPA")
    marker = z.read(PREFIX+"romfs.id").decode("utf-8", "replace").strip()
    parts = marker.split()
    fields = dict(p.split("=",1) for p in parts[1:] if "=" in p)
    if (not parts or parts[0] != "DMROMFSID1" or fields.get("title") != TITLE
        or fields.get("size") != "853814706" or not re.fullmatch(r"[0-9a-f]{16}",fields.get("index",""))):
        fail("RomFS identity doesn't match verified handoff (title/size/index): "+marker[:250])
    # The version field is NACP's display version, not necessarily the NUP's v131072.
    plist = plistlib.loads(z.read(PREFIX+"Info.plist"))
    if str(plist.get("MinimumOSVersion", "")) != "26.0":
        fail("not an iOS 26.0 IPA")
    shader_images = {x.filename:(x.file_size, x.CRC) for x in z.infolist()
                     if re.fullmatch(r"Payload/DmIOS\.app/msl/b-[^/]+\.img(?:\.[0-9]+)?", x.filename)}
    if not shader_images:
        fail("no NVN Metal image or split image parts; refusing invalid thin IPA")
    bases = {}
    for name in shader_images:
        base, dot, suffix = name.rpartition(".img")
        stem = base + ".img"
        part = suffix[1:] if suffix.startswith(".") else None
        if part is not None and not part.isdigit():
            fail("invalid shader image part name: "+name)
        bases.setdefault(stem, []).append(part)
    if len(bases)!=1:
        fail("expected exactly one NVN shader image chain")
    parts = list(bases.values())[0]
    if len(parts)==1 and parts[0] is None:
        pass  # one original image
    elif None not in parts and all(p is not None for p in parts):
        numbered = sorted(int(p) for p in parts)
        if numbered!=list(range(len(numbered))):
            fail("missing/duplicate split shader image part")
        if len(numbered)<2:
            fail("unexpected single numbered shader image part")
    else:
        fail("mixed or unexpected Metal image parts")
    if sum(size for size,_ in shader_images.values()) < 20 * 1024 * 1024:
        fail("Metal image implausibly small")
    if any(x.lower().endswith("romfs.img") for x in names):
        fail("RomFS unexpectedly embedded; requires external RomFS")
    return marker, shader_images

def unpack(z, root):
    seen = set()
    for info in z.infolist():
        relative = PurePosixPath(info.filename)
        if relative.is_absolute() or ".." in relative.parts or "\\" in info.filename:
            fail("path traversal: "+info.filename)
        if info.filename in seen:
            fail("duplicate member "+info.filename)
        seen.add(info.filename)
        if ((info.external_attr >> 16) & 0o170000) == 0o120000:
            fail("symlink not supported: "+info.filename)
        out = root.joinpath(*relative.parts)
        if info.is_dir():
            out.mkdir(parents=True, exist_ok=True)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        with z.open(info) as f, out.open("wb") as dst:
            shutil.copyfileobj(f, dst, CHUNK)
        mode = (info.external_attr >> 16) & 0o777
        if mode: out.chmod(mode)

def rezip(root, destination, original_compression):
    """Keep the exact source ZIP entry compression method, notably split .img.N.

    NXNative compresses these images (up to 2 GB each) in the IPA.
    Storing them instead balloons a valid 3.48 GB IPA to 6.08 GB and risks
    ZIP64/sideload rejection. Changes to launcher/env are small.
    """
    with zipfile.ZipFile(destination, "w", allowZip64=True) as z:
        for path in sorted((root/"Payload").rglob("*")):
            if not path.is_file(): continue
            name = path.relative_to(root).as_posix()
            method = original_compression.get(name, zipfile.ZIP_DEFLATED)
            if method not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                fail("unsupported original ZIP compression for "+name)
            z.write(path, name, compress_type=method,
                    compresslevel=6 if method == zipfile.ZIP_DEFLATED else None)
