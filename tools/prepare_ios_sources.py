#!/usr/bin/env python3
"""Validate local AOT output and apply only the ARM64 barrier translation."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATED = ROOT / "generated/default"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--generated-dir", type=Path, default=GENERATED)
    args = parser.parse_args()
    generated = args.generated_dir.resolve()
    expected_root = (ROOT / "generated").resolve()
    if expected_root not in generated.parents:
        parser.error("generated-dir precisa ficar dentro de generated/")

    sources = sorted(generated.glob("*.cpp"))
    if not sources:
        print(f"nenhum arquivo C++ gerado em {generated}", file=sys.stderr)
        return 1
    source_list = generated / "sources.cmake"
    if not source_list.is_file():
        print(f"ReXGlue não criou {source_list.name}", file=sys.stderr)
        return 1

    result = subprocess.run(
        [sys.executable, str(ROOT / "tools/patch_ios_memory_barriers.py"),
         *[str(path) for path in sources]],
        cwd=ROOT,
        check=False,
    )
    if result.returncode:
        return result.returncode
    tiling = subprocess.run(
        [sys.executable, str(ROOT / "tools/patch_wolverine_tiling.py"),
         *[str(path) for path in sources]],
        cwd=ROOT,
        check=False,
    )
    if tiling.returncode:
        return tiling.returncode
    from patch_logan import patch_aot
    patch_aot(generated)
    import os
    leaf_args=[sys.executable,str(ROOT/"tools/patch_wolverine_leaf_args.py")]
    if os.environ.get("XOWUE2IOS_LEAF_ARGS","0")=="1":
        leaf_args.append("--apply")
    run=subprocess.run(leaf_args+[str(p) for p in sources],cwd=ROOT,check=False)
    if run.returncode:return run.returncode
    print(f"fontes AOT preparadas: {len(sources)} arquivos; geração local preservada")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
