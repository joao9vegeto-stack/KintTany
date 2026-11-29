#!/usr/bin/env python3
"""Package an unsigned IPA without copying private game data into the app."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import zipfile


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    app = args.app.resolve()
    output = args.output.resolve()
    if not app.is_dir() or app.suffix != ".app":
        parser.error(f"bundle iOS inválido: {app}")
    if not (app / "Info.plist").is_file():
        parser.error("Info.plist ausente no bundle")
    if not (app / "xowue2ios").is_file():
        parser.error("executável xowue2ios ausente no bundle")

    forbidden = [path for path in app.rglob("*") if path.is_file()
                 and path.name.lower() in {"default.xex", "default.xcp"}]
    if forbidden:
        parser.error("o bundle não pode conter XEX ou XCP do jogo")

    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(output.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for root, dirs, files in os.walk(app):
            dirs.sort()
            files.sort()
            for name in files:
                path = Path(root) / name
                if path.is_symlink():
                    parser.error(f"symlink inesperado no bundle: {path}")
                archive.write(path, Path("Payload") / app.name / path.relative_to(app))
    temporary.replace(output)
    print(f"IPA unsigned: {output} ({output.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
