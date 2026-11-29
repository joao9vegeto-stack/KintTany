#!/usr/bin/env python3
"""Translate ReXGlue PPC barrier and Xenon pause markers for ARM64 iOS AOT."""

from __future__ import annotations

import argparse
import collections
import glob
import os
import re
import sys

BARRIERS = ("sync", "lwsync", "eieio", "isync", "ptesync", "msync")
SPIN_HINTS = ("db8cyc", "db10cyc", "db12cyc", "db14cyc", "db16cyc")

BARRIER_MARKER = re.compile(
    r"^(?P<indent>[ \t]*)//[ \t]*(?P<mn>sync|lwsync|eieio|isync|ptesync|msync)"
    r"(?:[ \t]+(?P<ops>[^\r\n]*))?(?P<nl>\r?\n|\Z)", re.MULTILINE)
SPIN_MARKER = re.compile(
    r"^(?P<indent>[ \t]*)//[ \t]*(?P<mn>db8cyc|db10cyc|db12cyc|db14cyc|db16cyc)"
    r"(?:[ \t]+[^\r\n]*)?(?P<nl>\r?\n|\Z)", re.MULTILINE)
UNIMPLEMENTED_STUB = re.compile(
    r"^[ \t]*// UNIMPLEMENTED: (?P<mn>sync|lwsync|eieio|isync|ptesync|msync|"
    r"db8cyc|db10cyc|db12cyc|db14cyc|db16cyc)\r?\n"
    r"[ \t]*REX_UNIMPLEMENTED\(0x[0-9A-Fa-f]+, \"(?P=mn)\"\);(?:\r?\n|\Z)",
    re.MULTILINE)
FENCE_AHEAD = re.compile(
    r"^[ \t]*(?:std::atomic_thread_fence\(|"
    r"__asm__ __volatile__\(\"dmb (?:ish|ishld)\" ::: \"memory\"\);|"
    r"__asm__ __volatile__\(\"isb\" ::: \"memory\"\);)", re.MULTILINE)
PAUSE_AHEAD = re.compile(
    r"^[ \t]*std::atomic_signal_fence\(std::memory_order_seq_cst\);", re.MULTILINE)
OUR_FENCE = re.compile(
    r"^[ \t]*(?:std::atomic_thread_fence\(std::memory_order_\w+\);|"
    r"__asm__ __volatile__\(\"isb\" ::: \"memory\"\);)"
    r"[ \t]*// XOWUE2IOS AOT BARRIER "
    r"(?:sync|lwsync|eieio|isync|ptesync|msync)(?:\r?\n|\Z)", re.MULTILINE)
OUR_SPIN = re.compile(
    r"^[ \t]*std::atomic_signal_fence\(std::memory_order_seq_cst\);"
    r"[ \t]*// XOWUE2IOS AOT SPINHINT "
    r"(?:db8cyc|db10cyc|db12cyc|db14cyc|db16cyc)(?:\r?\n|\Z)", re.MULTILINE)
REMAINING_UNIMPLEMENTED = re.compile(
    r"REX_UNIMPLEMENTED\((?P<address>0x[0-9A-Fa-f]+),\s*\"(?P<mnemonic>[^\"]+)\"\)")


def line_ending(marker: re.Match[str]) -> str:
    newline = marker.group("nl")
    if newline == "\r\n":
        return "\r\n"
    return "\n"


def fence_order(mnemonic: str, operands: str) -> str:
    if mnemonic == "lwsync" or (mnemonic == "sync" and operands.strip() == "1"):
        return "acq_rel"
    return "seq_cst"


def make_fence(mnemonic: str, operands: str, newline: str, final_newline: bool) -> str:
    suffix = newline if final_newline else ""
    if mnemonic == "isync":
        return (f'\t__asm__ __volatile__("isb" ::: "memory");'
                f"  // XOWUE2IOS AOT BARRIER {mnemonic}{suffix}")
    return (f"\tstd::atomic_thread_fence(std::memory_order_{fence_order(mnemonic, operands)});"
            f"  // XOWUE2IOS AOT BARRIER {mnemonic}{suffix}")


def make_pause(mnemonic: str, newline: str, final_newline: bool) -> str:
    suffix = newline if final_newline else ""
    return ("\tstd::atomic_signal_fence(std::memory_order_seq_cst);"
            f"  // XOWUE2IOS AOT SPINHINT {mnemonic}{suffix}")


def following_stub(source: str, mnemonic: str) -> re.Match[str] | None:
    stub = UNIMPLEMENTED_STUB.match(source)
    return stub if stub and stub.group("mn") == mnemonic else None


def patch_markers(source: str, marker_re: re.Pattern[str], *, pause: bool):
    counts: collections.Counter[tuple[str, str]] = collections.Counter()
    pieces: list[str] = []
    cursor = 0

    for marker in marker_re.finditer(source):
        pieces.append(source[cursor:marker.end()])
        mnemonic = marker.group("mn")
        cursor = marker.end()
        tail = source[cursor:]

        already = PAUSE_AHEAD.match(tail) if pause else FENCE_AHEAD.match(tail)
        if already:
            counts[(mnemonic, "present")] += 1
            continue

        newline = line_ending(marker)
        marker_has_newline = bool(marker.group("nl"))
        stub = following_stub(tail, mnemonic)
        if stub:
            stub_text = stub.group(0)
            final_newline = stub_text.endswith(("\n", "\r\n"))
            ending = "\r\n" if "\r\n" in stub_text else "\n"
            cursor += stub.end()
            counts[(mnemonic, "replace")] += 1
        else:
            final_newline = marker_has_newline
            ending = newline
            counts[(mnemonic, "insert")] += 1

        # If the marker was the last line without a newline, separate the new
        # instruction from the // comment. Preserve the source's line ending.
        prefix = "" if marker_has_newline else newline
        if pause:
            replacement = make_pause(mnemonic, ending, final_newline)
        else:
            replacement = make_fence(mnemonic, marker.group("ops") or "", ending, final_newline)
        pieces.append(prefix + replacement)

    pieces.append(source[cursor:])
    return "".join(pieces), counts


def strip_our_changes(source: str) -> str:
    source = OUR_FENCE.sub("", source)
    source = OUR_SPIN.sub("", source)
    source = UNIMPLEMENTED_STUB.sub("", source)
    return re.sub(r"(?m)^#include <atomic>\r?\n", "", source, count=1)


def patch_source(source: str):
    barrier_source, barrier_counts = patch_markers(source, BARRIER_MARKER, pause=False)
    patched, spin_counts = patch_markers(barrier_source, SPIN_MARKER, pause=True)
    if "std::atomic_" in patched and "#include <atomic>" not in patched:
        patched = "#include <atomic>\n" + patched

    problems: list[str] = []
    if strip_our_changes(source) != strip_our_changes(patched):
        problems.append("o patch alterou texto fora das barreiras/hints")
    for marker in BARRIER_MARKER.finditer(patched):
        if not FENCE_AHEAD.match(patched[marker.end():]):
            line = patched.count("\n", 0, marker.start()) + 1
            problems.append(f"barreira {marker.group('mn')} sem fence na linha {line}")
    for marker in SPIN_MARKER.finditer(patched):
        if not PAUSE_AHEAD.match(patched[marker.end():]):
            line = patched.count("\n", 0, marker.start()) + 1
            problems.append(f"hint {marker.group('mn')} sem ISB na linha {line}")
    remaining = list(REMAINING_UNIMPLEMENTED.finditer(patched))
    if remaining:
        examples = ", ".join(
            f"{item.group('mnemonic')}@{item.group('address')}" for item in remaining[:8]
        )
        problems.append(
            f"ReXGlue ainda deixou {len(remaining)} instruções sem implementação: {examples}"
        )
    return patched, barrier_counts, spin_counts, problems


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
        print("patch ARM64: nenhuma fonte AOT encontrada", file=sys.stderr)
        return 1

    records = []
    for filename in files:
        with open(filename, "r", encoding="utf-8", newline="") as handle:
            original = handle.read()
        patched, barriers, spins, problems = patch_source(original)
        records.append((filename, original, patched, barriers, spins, problems))

    errors = [(name, problem) for name, _, _, _, _, problems in records for problem in problems]
    if errors:
        for name, problem in errors:
            print(f"ERRO {name}: {problem}", file=sys.stderr)
        return 2

    barrier_count = sum(sum(counts.values()) for _, _, _, counts, _, _ in records)
    spin_count = sum(sum(counts.values()) for _, _, _, _, counts, _ in records)
    changed = 0
    for filename, original, patched, _, _, _ in records:
        if patched == original:
            continue
        temporary = filename + ".semantics.tmp"
        with open(temporary, "w", encoding="utf-8", newline="") as handle:
            handle.write(patched)
        os.replace(temporary, filename)
        changed += 1

    print(f"AOT ARM64: {barrier_count} barreiras, {spin_count} hints Xenon, {changed}/{len(files)} fontes alteradas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
