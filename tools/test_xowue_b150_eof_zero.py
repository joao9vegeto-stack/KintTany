#!/usr/bin/env python3
"""Guard against EOF instrumentation that changes guest execution."""
import re
from pathlib import Path

root = Path(__file__).resolve().parents[1]
engine = (root / "Runtime" / "XOWUEEngine.cpp").read_text(encoding="utf-8")
header = (root / "Runtime" / "xowue_engine.h").read_text(encoding="utf-8")
swift = (root / "iOS" / "App" / "XOWUEApp.swift").read_text(encoding="utf-8")
patcher = (root / "tools" / "patch_xowue_stream_memset_probe.py").read_text(encoding="utf-8")

for forbidden in (
    "xowue_exp_eof_zero_apply",
    "xowue_set_exp_eof_zero_enabled",
    "xowue_prepare_stream_skip",
    "xowue_trace_stream_skip_done",
    "xowue_stream_skip_abort_outer",
    "B150_EOF_ZERO_APPLIED",
    "B164_STREAM_EOF_ABORT",
    "g_b163StreamEofHandoff",
    "g_b164StreamSkipAbortOuterPending",
):
    assert forbidden not in engine, f"execution-changing EOF hook remains in engine: {forbidden}"
assert "xowue_set_exp_eof_zero_enabled" not in header
assert "XOWUE_EXP_EOF_ZERO" not in swift
assert not re.search(
    r"ctx\.r3\.u64\s*=\s*ctx\.r22\.u64;\s*goto\s+loc_82579100;",
    engine,
), "legacy B164 inline return still changes guest stream flow"

assert "def _reject_legacy_execution_hooks(source: str)" in patcher
assert "def _patch_eof_zero_probe(" not in patcher
assert "def _patch_stream_skip_loop(" not in patcher
assert "STREAM_SKIP_PREP_CALL =" not in patcher
assert "EOF_ZERO_CALL =" not in patcher
assert "ctx.r3.u64 = ctx.r22.u64;\n            goto loc_82579100;" not in patcher

b149_start = engine.index("void xowue_trace_stream_eof_poll_b149(")
b149_end = engine.index("\n}\n", b149_start) + 2
b149 = engine[b149_start:b149_end]
assert "B149_STREAM_EOF_POLL" in b149
assert "B149_STREAM_LAST_READS" in b149
assert "PPC_STORE_U32" not in b149
assert "storeGuestBe32" not in b149
assert "std::memset" not in b149
assert "B148_STREAM_EOF_POLL" in engine
assert "B149_CHUNK_IDX_OOB" in engine
print("PASS: stream EOF/chunk instrumentation is log-only; original PPC read and parser flow is preserved")
