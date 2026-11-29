#!/usr/bin/env python3
"""Validate the supplied Wolverine XEX against the project input fingerprint."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

EXECUTION_INFO_OPTIONAL_HEADER = 0x00040006


def u32be(data: bytes, offset: int, label: str) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise ValueError(f"campo {label} fora do arquivo")
    return int.from_bytes(data[offset : offset + 4], "big")


def inspect_xex(path: Path) -> dict[str, object]:
    data = path.read_bytes()
    if len(data) < 24 or data[:4] != b"XEX2":
        raise ValueError("o arquivo não tem um cabeçalho XEX2 válido")

    header_size = u32be(data, 8, "header_size")
    optional_count = u32be(data, 20, "optional_header_count")
    table_end = 24 + optional_count * 8
    if header_size < table_end or header_size > len(data):
        raise ValueError("tabela de optional headers fora dos limites do XEX")

    execution_info_offset: int | None = None
    for index in range(optional_count):
        entry_offset = 24 + index * 8
        optional_id = u32be(data, entry_offset, "optional_header_id")
        value = u32be(data, entry_offset + 4, "optional_header_value")
        if optional_id == EXECUTION_INFO_OPTIONAL_HEADER:
            if execution_info_offset is not None:
                raise ValueError("optional header Execution Info duplicado")
            execution_info_offset = value

    if execution_info_offset is None:
        raise ValueError("optional header Execution Info não encontrado")
    if execution_info_offset + 16 > len(data):
        raise ValueError("Execution Info está fora dos limites do XEX")

    info = data[execution_info_offset : execution_info_offset + 16]
    return {
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "magic": data[:4].decode("ascii"),
        "media_id": info[0:4].hex(),
        "execution_version_u32": f"{int.from_bytes(info[4:8], 'big'):08x}",
        "execution_base_version_u32": f"{int.from_bytes(info[8:12], 'big'):08x}",
        "title_id": info[12:16].hex(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("xex", nargs="?", default="game/default.xex")
    parser.add_argument(
        "--metadata",
        default=str(Path(__file__).resolve().parents[1] / "docs" / "XEX_INPUT.json"),
    )
    args = parser.parse_args()

    path = Path(args.xex)
    metadata_path = Path(args.metadata)
    try:
        observed = inspect_xex(path)
        expected = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"XEX inválido: {error}", file=sys.stderr)
        return 2

    keys = (
        "size_bytes",
        "sha256",
        "magic",
        "title_id",
        "media_id",
        "execution_version_u32",
        "execution_base_version_u32",
    )
    mismatches = [
        f"{key}: esperado {expected.get(key)!r}, recebido {observed.get(key)!r}"
        for key in keys
        if expected.get(key) != observed.get(key)
    ]
    if mismatches:
        print("O arquivo não corresponde ao XEX de entrada registrado:", file=sys.stderr)
        for mismatch in mismatches:
            print(f"- {mismatch}", file=sys.stderr)
        return 1

    print(json.dumps(observed, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

