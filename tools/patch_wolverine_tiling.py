#!/usr/bin/env python3
"""Fix the UE3 Wolverine predicated-tiling initialization in native ARM64 AOT.

The same game instruction was independently identified by XMOW-nx and
Singularity-nx. This tool patches the translated STORE in the generated C++,
not an XEX address or the emulator runtime. Guarded by a unique PPC opcode
marker: never guess an offset if another executable layout is encountered.
The XEX remains private and completely unchanged.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

SITE = re.compile(
    r"(?m)^(?P<indent>[ \t]*)// stw r11,-30488\(r6\)\r?\n"
    r"(?P=indent)(?P<statement>REX_STORE_(?:D_)?U32\([^;\n]+\);)"
)
MARK = "XOWUE2IOS: GUseTilingMode=0 (predicated tiling disabled)"
TARGET = "ctx.r11.u32"


def patch_text(original: str) -> tuple[str, int, int]:
    if MARK in original:
        if original.count(MARK) != 1:
            raise ValueError("duplicated tiling marker in a translation unit")
        return original, 0, 1
    found = list(SITE.finditer(original))
    valid = [
        m for m in found
        if "ctx.r6.u32" in m.group("statement")
        and TARGET in m.group("statement")
        and "-30488" in m.group("statement")
    ]
    if found and len(found) != len(valid):
        raise ValueError("suspicious Wolverine tiling signature; no blind patch")
    if not valid:
        return original, 0, 0
    if len(valid) != 1:
        raise ValueError("ambiguous Wolverine tiling stores within file")
    m = valid[0]
    # Replace the value written into GUseTilingMode, NOT r11 itself.
    replacement = (
        m.group("indent") + "// " + MARK + "\n"
        + m.group("indent") + m.group("statement").replace(TARGET, "0u")
    )
    return original[:m.start()] + replacement + original[m.end():], 1, 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    changes = []
    fresh = old = 0
    for source in args.sources:
        original = source.read_text(encoding="utf-8")
        patched, add, present = patch_text(original)
        fresh += add
        old += present
        if patched != original:
            changes.append((source, patched))
    if fresh + old != 1:
        raise SystemExit(
            f"Wolverine tiling: expected exactly ONE verified target, found "
            f"{fresh} new + {old} already patched. Refusing to produce an "
            "unverified build; inspect the private XEX codegen for this revision."
        )
    for source, patched in changes:
        temp = source.with_suffix(source.suffix + ".tiling.tmp")
        temp.write_text(patched, encoding="utf-8")
        temp.replace(source)
        print(f"Wolverine tiling patch: verified {source.name}")
    if old:
        print("Wolverine tiling patch: already applied; reusing cached AOT")
    print("Wolverine tiling patch: GUseTilingMode disabled at native guest store")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
