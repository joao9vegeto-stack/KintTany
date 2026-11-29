#!/usr/bin/env python3
"""Return terminal UE3 decompressed-stream reads instead of waiting forever."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

FUNCTION = re.compile(
    r"PPC_FUNC_IMPL\(__imp__(sub_[0-9A-Fa-f]{8})\)\s*\{"
)
TARGET = "sub_82575480"
TRACE_ANCHOR = "xowue_trace_stream_eof_poll_b149(ctx, base);"
DECLARATION = "bool xowue_stream_terminal_eof(PPCContext &ctx, uint8_t *base);"
GUARD = (
    "if (xowue_stream_terminal_eof(ctx, base)) {\n"
    "        ctx.r3.u64 = 0u;\n"
    "        return;\n"
    "    }"
)


def _function_span(source: str):
    matches = list(FUNCTION.finditer(source))
    found = [i for i, match in enumerate(matches) if match.group(1) == TARGET]
    if len(found) != 1:
        raise RuntimeError(
            f"expected exactly one {TARGET} in generated AOT, found {len(found)}"
        )
    index = found[0]
    start = matches[index].start()
    end = matches[index + 1].start() if index + 1 < len(matches) else len(source)
    return start, end


def _ensure_declaration(source: str, function_marker: str) -> str:
    count = source.count(DECLARATION)
    if count == 1:
        return source
    if count != 0:
        raise RuntimeError("duplicated terminal EOF helper declaration")
    if source.count(function_marker) != 1:
        raise RuntimeError("terminal EOF function declaration anchor is not unique")
    return source.replace(function_marker, DECLARATION + "\n\n" + function_marker, 1)


def patch_source(source: str) -> tuple[str, bool]:
    start, end = _function_span(source)
    body = source[start:end]
    guard_count = body.count(GUARD)
    helper_call_count = body.count("xowue_stream_terminal_eof(ctx, base)")
    if guard_count > 1 or helper_call_count > 1:
        raise RuntimeError("duplicated terminal EOF guard in AOT")
    if guard_count == 0:
        if helper_call_count != 0:
            raise RuntimeError("partial terminal EOF guard in AOT")
        if body.count(TRACE_ANCHOR) != 1:
            raise RuntimeError(
                "expected one B149 EOF diagnostic before the guest function body"
            )
        body = body.replace(TRACE_ANCHOR, TRACE_ANCHOR + "\n    " + GUARD, 1)
        source = source[:start] + body + source[end:]
        inserted = True
    else:
        inserted = False

    source = _ensure_declaration(source, f"PPC_FUNC_IMPL(__imp__{TARGET})")
    if source.count(GUARD) != 1:
        raise RuntimeError("terminal EOF guard count is not exactly one")
    return source, inserted


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ppc-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    paths = sorted(args.ppc_dir.glob("ppc_recomp.*.cpp"))
    if not paths:
        raise SystemExit(f"no generated ppc_recomp.*.cpp files in {args.ppc_dir}")

    found = 0
    inserted = 0
    patched_files = []
    for path in paths:
        original = path.read_text(encoding="utf-8")
        if f"PPC_FUNC_IMPL(__imp__{TARGET})" not in original:
            continue
        found += 1
        patched, changed = patch_source(original)
        inserted += int(changed)
        if patched != original:
            temporary = path.with_suffix(path.suffix + ".stream-eof.tmp")
            temporary.write_text(patched, encoding="utf-8", newline="\n")
            temporary.replace(path)
            patched_files.append(path.name)

    if found != 1 or inserted not in (0, 1):
        raise SystemExit(
            "expected exactly one target function and at most one insertion; "
            f"found={found} inserted={inserted}"
        )

    report = {
        "guest_function": "0x82575480",
        "guest_stream_cursor_offset": "0x88",
        "chunk_table_pointer_offset": "0xAC",
        "chunk_entry_size": 16,
        "eof_rule": (
            "return r3=0 only when the cursor equals the logical end of the "
            "final chunk and requested length is nonzero"
        ),
        "inserted": inserted,
        "patched_files": patched_files,
        "other_stream_reads_changed": False,
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    print("XOWUE_STREAM_TERMINAL_EOF_PATCH " + json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
