#!/usr/bin/env python3
"""Compile the Wolverine asset catalog and package an unsigned, game-data-free IPA."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import tempfile
import zipfile


def merge_dict(destination: dict, source: dict) -> dict:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(destination.get(key), dict):
            merge_dict(destination[key], value)
        else:
            destination[key] = value
    return destination


def compile_assets(app: Path, assets: Path) -> None:
    xcrun = shutil.which("xcrun")
    if not xcrun:
        raise RuntimeError("xcrun ausente; actool precisa do Xcode")
    if not assets.is_dir():
        raise RuntimeError(f"asset catalog ausente: {assets}")
    with (app / "Info.plist").open("rb") as handle:
        bundle_info = plistlib.load(handle)
    minimum_os = bundle_info.get("MinimumOSVersion")
    if not isinstance(minimum_os, str) or not minimum_os:
        raise RuntimeError("MinimumOSVersion ausente no Info.plist")

    with tempfile.TemporaryDirectory(prefix="xowue2ios-actool-") as temp:
        partial = Path(temp) / "asset-info.plist"
        command = [
            xcrun, "--sdk", "iphoneos", "actool",
            "--compile", str(app),
            "--platform", "iphoneos",
            "--minimum-deployment-target", minimum_os,
            "--app-icon", "AppIcon",
            "--target-device", "iphone",
            "--target-device", "ipad",
            "--output-partial-info-plist", str(partial),
            str(assets),
        ]
        subprocess.run(command, check=True)
        if partial.is_file():
            with partial.open("rb") as handle:
                partial_info = plistlib.load(handle)
            merge_dict(bundle_info, partial_info)
            with (app / "Info.plist").open("wb") as handle:
                plistlib.dump(bundle_info, handle, sort_keys=False)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--assets",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "ios/Assets.xcassets",
    )
    args = parser.parse_args()

    app = args.app.resolve()
    output = args.output.resolve()
    assets = args.assets.resolve()
    if not app.is_dir() or app.suffix != ".app":
        parser.error(f"bundle iOS inválido: {app}")
    if not (app / "Info.plist").is_file():
        parser.error("Info.plist ausente no bundle")
    if not (app / "xowue2ios").is_file():
        parser.error("executável xowue2ios ausente no bundle")

    try:
        compile_assets(app, assets)
    except (OSError, subprocess.CalledProcessError, RuntimeError) as error:
        parser.error(f"falha ao compilar Assets.xcassets: {error}")

    forbidden = [
        path for path in app.rglob("*")
        if path.is_file() and (
            path.suffix.lower() in {".xex", ".xexp", ".xcp", ".iso"}
            or re.match(r"(?i)^tu[_-]", path.name)
        )
    ]
    if forbidden:
        parser.error("o bundle não pode conter executáveis, atualizações ou imagens do jogo")
    if any(path.is_dir() and path.name.lower() == "game" for path in app.rglob("*")):
        parser.error("o bundle não pode conter a pasta game/")
    symlinks = [path for path in app.rglob("*") if path.is_symlink()]
    if symlinks:
        parser.error(f"symlink inesperado no bundle: {symlinks[0]}")

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()
    for signing_path in (app / "_CodeSignature", app / "embedded.mobileprovision"):
        if signing_path.is_dir():
            shutil.rmtree(signing_path)
        elif signing_path.exists():
            signing_path.unlink()
    if shutil.which("codesign"):
        for signature in app.rglob("*.dylib"):
            if signature.is_file() and not signature.is_symlink():
                subprocess.run(["codesign", "--remove-signature", str(signature)],
                               check=False, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL)
        subprocess.run(["codesign", "--remove-signature", str(app)],
                       check=False, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for root, dirs, files in os.walk(app):
            dirs.sort()
            files.sort()
            for name in files:
                path = Path(root) / name
                arcname = Path("Payload") / app.name / path.relative_to(app)
                archive.write(path, str(arcname))
    temporary.replace(output)
    print(f"IPA unsigned: {output} ({output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
