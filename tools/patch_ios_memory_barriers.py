#!/usr/bin/env python3
"""Translate ReXGlue PPC memory barriers to ARM64 after code generation.

Adapted from the BSD-3-Clause barrier patch in the Gears of War 2 Android
port. No game addresses, assets or game-specific changes are included.
"""

from __future__ import annotations

import argparse
import collections
import glob
import os
import re
import sys

MARKER = re.compile(
    r"^(?P<indent>[ \t]*)//[ \t]*(?P<mn>sync|lwsync|eieio|isync|ptesync)"
    r"(?:[ \t]+(?P<ops>[^\r\n]*))?(?P<nl>\r?\n|\Z)",
    re.MULTILINE,
)
OUR_FENCE = re.compile(
    r"^[ \t]*__asm__ __volatile__\(\"dmb (?:ish|ishld)\" ::: \"memory\"\);"
    r"[ \t]*// XOWUE2IOS MEMBARRIER (?:sync|lwsync|eieio|isync|ptesync)(?:\r?\n|\Z)",
    re.MULTILINE,
)
ANY_FENCE = re.compile(
    r"^[ \t]*(?:__asm__ __volatile__\(\"dmb (?:ish|ishld)\" ::: \"memory\"\);|"
    r"std::atomic_thread_fence\([^\n]*\);)",
    re.MULTILINE,
)
ISYNC_STUB = re.compile(
    r"^[ \t]*// UNIMPLEMENTED: isync\r?\n"
    r"[ \t]*REX_UNIMPLEMENTED\(0x[0-9A-Fa-f]+, \"isync\"\);(?:\r?\n|\Z)",
    re.MULTILINE,
)
LEFTOVER = re.compile(r"// UNIMPLEMENTED: (?:sync|lwsync|eieio|isync|ptesync)\b")


def fence_line(mnemonic: str, newline: str) -> str:
    instruction = "dmb ishld" if mnemonic == "isync" else "dmb ish"
    return (
        f'\t__asm__ __volatile__("{instruction}" ::: "memory");'
        f"  // XOWUE2IOS MEMBARRIER {mnemonic}{newline}"
    )


def patch_source(source: str) -> tuple[str, collections.Counter[str]]:
    counts: collections.Counter[str] = collections.Counter()
    pieces: list[str] = []
    cursor = 0

    for marker in MARKER.finditer(source):
        pieces.append(source[cursor:marker.start()])
        pieces.append(marker.group(0))
        cursor = marker.end()
        suffix = source[cursor:]

        if ANY_FENCE.match(suffix):
            counts[marker.group("mn")] += 1
            continue

        mnemonic = marker.group("mn")
        if mnemonic == "isync":
            stub = ISYNC_STUB.match(suffix)
            if stub:
                newline = "\r\n" if stub.group(0).endswith("\r\n") else "\n"
                pieces.append(fence_line(mnemonic, newline))
                cursor += stub.end()
                counts[mnemonic] += 1
                continue

        newline = marker.group("nl")
        pieces.append(fence_line(mnemonic, newline or ""))
        counts[mnemonic] += 1

    pieces.append(source[cursor:])
    return "".join(pieces), counts


def verify(source: str, patched: str) -> list[str]:
    issues: list[str] = []
    normalized = OUR_FENCE.sub("", patched)
    normalized = ISYNC_STUB.sub("", normalized)
    original = ISYNC_STUB.sub("", source)
    if normalized.rstrip("\r\n") != original.rstrip("\r\n"):
        issues.append("o patch alterou texto fora das barreiras reconhecidas")

    for marker in MARKER.finditer(patched):
        if not ANY_FENCE.match(patched[marker.end():]):
            line = patched.count("\n", 0, marker.start()) + 1
            issues.append(f"barreira {marker.group('mn')} sem fence na linha {line}")
    if LEFTOVER.search(patched):
        issues.append("permanece uma chamada REX_UNIMPLEMENTED de barreira PPC")
    return issues


def expand(paths: list[str]) -> list[str]:
    result: list[str] = []
    for path in paths:
        result.extend(glob.glob(path) if any(char in path for char in "*?[") else [path])
    return sorted(set(result))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", nargs="*", default=["generated/default/*.cpp"])
    args = parser.parse_args()
    files = expand(args.paths)
    if not files:
        print("barrier patch: nenhuma fonte gerada encontrada", file=sys.stderr)
        return 1

    results = []
    for filename in files:
        with open(filename, "r", encoding="utf-8", newline="") as handle:
            original = handle.read()
        patched, counts = patch_source(original)
        results.append((filename, original, patched, counts, verify(original, patched)))

    errors = [(name, issue) for name, _, _, _, issues in results for issue in issues]
    if errors:
        for name, issue in errors:
            print(f"ERRO {name}: {issue}", file=sys.stderr)
        return 2

    total: collections.Counter[str] = collections.Counter()
    changed = 0
    for name, original, patched, counts, _ in results:
        total.update(counts)
        if patched == original:
            continue
        temporary = name + ".membarrier.tmp"
        with open(temporary, "w", encoding="utf-8", newline="") as handle:
            handle.write(patched)
        os.replace(temporary, name)
        changed += 1

    print(f"barreiras PPC: {sum(total.values())} sites verificados, {changed}/{len(files)} fontes atualizadas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
