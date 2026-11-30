#!/usr/bin/env python3
"""Apply the upstream Xenia/ReXGlue vector-pack alias fix to the pinned SDK."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

EXPECTED_SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"
VECTOR_SOURCE = Path("src/codegen/builders/vector.cpp")


def rewrite_function(source: str, name: str, body: str) -> str:
    signature = f"bool {name}(BuilderContext& ctx) {{"
    if source.count(signature) != 1:
        raise RuntimeError(f"expected exactly one {signature!r}")
    start = source.index(signature)
    close = source.find("\n}\n", start)
    if close < 0:
        raise RuntimeError(f"could not find the end of {name}")

    old_function = source[start : close + 2]
    marker = f"// XOWUE2iOS: stage {name} output before writing vD."
    if marker in old_function:
        return source
    if "ctx.v_temp()" in old_function or "ctx.v(ctx.insn.operands[0])" not in old_function:
        raise RuntimeError(f"{name} no longer matches the reviewed SDK implementation")

    return source[:start] + body + source[close + 2 :]


def patched_vpkuhus() -> str:
    return """bool build_vpkuhus(BuilderContext& ctx) {
  // Vector Pack Unsigned Halfword Unsigned Saturate
  // NOTE(tomc): _mm_packus_epi16 treats inputs as signed, so we need custom
  // saturation for unsigned. Unsigned halfwords >= 0x8000 would be interpreted
  // as negative and clamped to 0 instead of 0xFF.
  // XOWUE2iOS: stage build_vpkuhus output before writing vD.
  // vD may alias vA or vB, so do not overwrite either source while packing.
  for (size_t i = 0; i < 8; i++) {
    ctx.println("\\t{}.u8[{}] = {}.u16[{}] > 0xFF ? 0xFF : (uint8_t){}.u16[{}];",
                ctx.v_temp(), 15 - i, ctx.v(ctx.insn.operands[1]), 7 - i,
                ctx.v(ctx.insn.operands[1]), 7 - i);
    ctx.println("\\t{}.u8[{}] = {}.u16[{}] > 0xFF ? 0xFF : (uint8_t){}.u16[{}];",
                ctx.v_temp(), 7 - i, ctx.v(ctx.insn.operands[2]), 7 - i,
                ctx.v(ctx.insn.operands[2]), 7 - i);
  }
  ctx.println("\\t{} = {};", ctx.v(ctx.insn.operands[0]), ctx.v_temp());
  return true;
}"""


def patched_vpkuwus() -> str:
    return """bool build_vpkuwus(BuilderContext& ctx) {
  // Vector Pack Unsigned Word Unsigned Saturate
  // NOTE(tomc): _mm_packus_epi32 treats inputs as signed, so custom saturation
  // is needed for unsigned values. Saturate each u32 to [0, 0xFFFF].
  // XOWUE2iOS: stage build_vpkuwus output before writing vD.
  // vD may alias vA or vB, so do not overwrite either source while packing.
  for (size_t i = 0; i < 4; i++) {
    ctx.println("\\t{}.u16[{}] = {}.u32[{}] > 0xFFFF ? 0xFFFF : (uint16_t){}.u32[{}];",
                ctx.v_temp(), 7 - i, ctx.v(ctx.insn.operands[1]), 3 - i,
                ctx.v(ctx.insn.operands[1]), 3 - i);
    ctx.println("\\t{}.u16[{}] = {}.u32[{}] > 0xFFFF ? 0xFFFF : (uint16_t){}.u32[{}];",
                ctx.v_temp(), 3 - i, ctx.v(ctx.insn.operands[2]), 3 - i,
                ctx.v(ctx.insn.operands[2]), 3 - i);
  }
  ctx.println("\\t{} = {};", ctx.v(ctx.insn.operands[0]), ctx.v_temp());
  return true;
}"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", required=True, type=Path)
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    try:
        commit = subprocess.check_output(
            ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
        ).strip()
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"cannot identify SDK checkout at {sdk}") from exc
    if commit != EXPECTED_SDK_COMMIT:
        raise RuntimeError(
            f"pinned SDK mismatch: expected {EXPECTED_SDK_COMMIT}, got {commit}"
        )

    path = sdk / VECTOR_SOURCE
    source = path.read_text(encoding="utf-8")
    original = source
    source = rewrite_function(source, "build_vpkuhus", patched_vpkuhus())
    source = rewrite_function(source, "build_vpkuwus", patched_vpkuwus())
    if source != original:
        path.write_text(source, encoding="utf-8")
        print("Patched vpkuhus/vpkuwus destination-source aliasing")
    else:
        print("vpkuhus/vpkuwus alias fix already applied")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"patch_xowue2ios_codegen: {exc}", file=sys.stderr)
        raise SystemExit(1)
