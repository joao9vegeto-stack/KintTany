#!/usr/bin/env python3
"""Generate Wolverine AOT C++ locally with the pinned ReXGlue revision."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def run(command: list[str], cwd: Path | None = None) -> None:
    print("+ " + " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd or ROOT, check=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, default=ROOT / "out/sdk-ios-src")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "out/rexglue-host")
    parser.add_argument("--xex", type=Path, default=ROOT / "game/default.xex")
    args = parser.parse_args()

    if sys.platform != "darwin":
        parser.error("o codegen deste SDK deve ser compilado em macOS com Xcode")
    sdk = args.sdk.resolve()
    build_dir = args.build_dir.resolve()
    xex = args.xex.resolve()
    if not (sdk / "CMakeLists.txt").is_file():
        parser.error(f"SDK ausente: {sdk}; rode scripts/prepare-sdk-ios.sh")
    commit = subprocess.check_output(
        ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != SDK_COMMIT:
        parser.error(f"SDK deve estar no commit {SDK_COMMIT}; encontrado {commit}")
    if not xex.is_file():
        parser.error(f"XEX ausente: {xex}")
    run([sys.executable, str(ROOT / "tools/verify_xex.py"), str(xex)])

    manifest = ROOT / "xowue2_manifest.toml"
    stamp = ROOT / "generated/default/.xowue2_codegen.json"
    fingerprint = {
        "sdk_commit": SDK_COMMIT,
        "xex_sha256": digest(xex),
        "manifest_sha256": digest(manifest),
        "codegen_patch_sha256": digest(ROOT / "tools/patch_xowue2ios_codegen.py"),
    }
    sources = ROOT / "generated/default/sources.cmake"
    init_header = ROOT / "generated/default/xowue2ios_init.h"
    if stamp.is_file() and sources.is_file() and init_header.is_file():
        try:
            if json.loads(stamp.read_text(encoding="utf-8")) == fingerprint:
                run([sys.executable, str(ROOT / "tools/prepare_ios_sources.py")])
                print("AOT local reutilizado; XEX, manifesto e SDK não mudaram")
                return 0
        except (OSError, json.JSONDecodeError):
            pass

    cmake = shutil.which("cmake")
    if not cmake:
        parser.error("CMake não encontrado")
    configure = [
        cmake, "-S", str(sdk), "-B", str(build_dir), "-G", "Ninja",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DREXGLUE_USE_SDL=ON",
        "-DREXGLUE_USE_VULKAN=ON",
        "-DREXGLUE_BUILD_TESTS=OFF",
        "-DREXGLUE_ENABLE_TRACY=OFF",
        "-DREXGLUE_ENABLE_PERF_COUNTERS=OFF",
    ]
    run(configure)
    run([cmake, "--build", str(build_dir), "--target", "rexglue", "--parallel", "2"])

    candidates = [
        sdk / "out/macos-arm64/rexglue",
        build_dir / "src/rexglue/rexglue",
        build_dir / "src/rexglue/rexglue.exe",
    ]
    binary = next((candidate for candidate in candidates if candidate.is_file()), None)
    if binary is None:
        parser.error("o target rexglue terminou sem produzir o executável esperado")

    generated = ROOT / "generated/default"
    if generated.exists():
        shutil.rmtree(generated)
    run([str(binary), "codegen", "xowue2_manifest.toml"])
    run([sys.executable, str(ROOT / "tools/prepare_ios_sources.py")])
    stamp.write_text(json.dumps(fingerprint, indent=2) + "\n", encoding="utf-8")
    print("AOT concluído em generated/default; fontes e XEX continuam fora do Git")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
