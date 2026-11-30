#!/usr/bin/env python3
"""Validate the Wolverine XEX supplied to the iOS build."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path


EXPECTED_SHA256 = "b5afa6ff191194e5cc0a29302878b154baccfa7073868108c5e7416d08b3aa9a"
MINIMUM_XEX_SIZE = 0x200


def fail(message: str) -> int:
    print(f"XEX validation failed: {message}", file=sys.stderr)
    return 1


def main() -> int:
    args = sys.argv[1:]
    print_digest = bool(args and args[0] == "--print-sha256")
    if print_digest:
        args = args[1:]
    if len(args) != 1:
        return fail("usage: verify_xex.py [--print-sha256] PATH")

    path = Path(args[0])
    if not path.is_file():
        return fail(f"file not found: {path}")

    size = path.stat().st_size
    if size < MINIMUM_XEX_SIZE:
        return fail(f"file is too small to be a valid XEX2 image ({size} bytes)")

    with path.open("rb") as stream:
        if stream.read(4) != b"XEX2":
            return fail("header magic is not XEX2")

    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = os.environ.get("XOWUE2IOS_EXPECTED_XEX_SHA256", EXPECTED_SHA256).strip().lower()
    if digest != expected:
        return fail(f"SHA-256 mismatch: got {digest}; expected {expected}")

    if print_digest:
        print(digest)
        print(f"Validated XEX2: {size} bytes; SHA-256 {digest}", file=sys.stderr)
    else:
        print(f"Validated XEX2: {size} bytes; SHA-256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
