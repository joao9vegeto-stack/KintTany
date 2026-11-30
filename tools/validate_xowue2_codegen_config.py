#!/usr/bin/env python3
"""Preflight Wolverine's exact-title ReXGlue function map and verify AOT inclusion."""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "xowue2_manifest.toml"

EXPECTED_FUNCTIONS = 387
CODE_START = 0x822A0000
CODE_END = 0x83273BC4  # Exclusive; observed in the current XOWUE2iOS runtime log.
SETJMP_ADDRESS = 0x82E98B20
LONGJMP_ADDRESS = 0x82E98800
KNOWN_XEX_SHA256 = "b5afa6ff191194e5cc0a29302878b154baccfa7073868108c5e7416d08b3aa9a"
REFERENCE_XEX_SHA256 = "2f987f7ba3415bf9d1bc63bac3e671fd534eb33bb53878e816500c01bcd15378"


def fail(message: str) -> int:
    print(f"XOWUE2iOS codegen validation failed: {message}", file=sys.stderr)
    return 1


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--generated", type=Path)
    args = parser.parse_args()

    try:
        manifest = tomllib.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        return fail(f"cannot read manifest: {exc}")

    entrypoint = manifest.get("entrypoint", {})
    functions = entrypoint.get("functions", {})
    if len(functions) != EXPECTED_FUNCTIONS:
        return fail(f"expected {EXPECTED_FUNCTIONS} same-title function entries; found {len(functions)}")
    if entrypoint.get("setjmp_address") != SETJMP_ADDRESS:
        return fail(f"setjmp_address must be 0x{SETJMP_ADDRESS:08X}")
    if entrypoint.get("longjmp_address") != LONGJMP_ADDRESS:
        return fail(f"longjmp_address must be 0x{LONGJMP_ADDRESS:08X}")

    expected_names: set[str] = set()
    parsed_addresses: set[int] = set()
    for key, config in functions.items():
        try:
            address = int(key, 0)
        except (TypeError, ValueError):
            return fail(f"invalid function address key {key!r}")
        if address % 4:
            return fail(f"unaligned guest function 0x{address:08X}")
        if not CODE_START <= address < CODE_END:
            return fail(f"guest function 0x{address:08X} is outside observed executable range")
        name = config.get("name") if isinstance(config, dict) else None
        expected = f"sub_{address:08X}"
        if name != expected:
            return fail(f"0x{address:08X} must be named {expected}; found {name!r}")
        parsed_addresses.add(address)
        expected_names.add(name)

    for address in (SETJMP_ADDRESS, LONGJMP_ADDRESS):
        if address % 4 or not CODE_START <= address < CODE_END:
            return fail(f"exception handler 0x{address:08X} is outside observed executable range")

    for address in (0x82B98968, 0x82BBF518):
        if address not in parsed_addresses:
            return fail(f"known overlapping map entry 0x{address:08X} is missing")

    if args.generated is not None:
        generated = args.generated.resolve()
        if not generated.is_dir():
            return fail(f"generated AOT directory is missing: {generated}")
        sources = list(generated.rglob("*.cpp"))
        if not sources:
            return fail(f"no generated C++ sources in {generated}")
        found: set[str] = set()
        token = re.compile(r"\bsub_[0-9A-Fa-f]{8}\b")
        for source in sources:
            try:
                found.update(token.findall(source.read_text(encoding="utf-8", errors="replace")))
            except OSError as exc:
                return fail(f"cannot inspect generated source {source}: {exc}")
        missing = sorted(expected_names - found)
        if missing:
            sample = ", ".join(missing[:12])
            return fail(f"{len(missing)} configured symbols are absent from generated AOT: {sample}")
        print(f"generated AOT contains all {len(expected_names)} configured Wolverine functions")

    print(
        f"manifest valid: {len(functions)} mapped entries, setjmp/longjmp present, "
        f"guest code range 0x{CODE_START:08X}-0x{CODE_END:08X}"
    )
    print(
        f"reference XEX {REFERENCE_XEX_SHA256} differs from this branch's pinned XEX "
        f"{KNOWN_XEX_SHA256}; the code range and two existing gap addresses match, "
        "so the exact-XEX build and runtime log remain the compatibility check"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
