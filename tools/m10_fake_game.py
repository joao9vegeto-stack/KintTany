#!/usr/bin/env python3
"""Pasta NPUA80918 sintetica: PARAM.SFO e PSARC validos, sem nada do jogo.

Cada PSARC tem um unico arquivo de texto. Serve para levar o boot alem da
abertura dos arquivos (init do GCM, audio, jobs) sem conteudo protegido.
  m10_fake_game.py PASTA [--lists]    cria; --lists inclui ARCHIVES e as outras
  m10_fake_game.py --sums             inicio do SHA-256 das tres listas
"""
import hashlib, re, struct, sys, zlib
from pathlib import Path

INC = Path(__file__).resolve().parent.parent / "ios/m10/game_files.inc"
FILES = re.findall(r'\{ "([^"]+)", \d+ull, \'(.)\' \}', INC.read_text())

def names(which):
    got = [n for n, k in FILES if k == which]
    return "\r\n".join([str(len(got)), *got]).encode()

LISTS = {"ARCHIVES": names("A"), "LOCALIZED_ARCHIVES": names("L"), "PATCHES": b"5"}

def param_sfo(fields):
    keys = data = index = b""
    for name, value in sorted(fields.items()):
        raw = value.encode() + b"\0"
        index += struct.pack("<HHIII", len(keys), 0x0204, len(raw), len(raw), len(data))
        keys += name.encode() + b"\0"
        data += raw
    keys += b"\0" * (-len(keys) % 4)
    k = 20 + len(index)
    return struct.pack("<4sIIII", b"\0PSF", 0x101, k, k + len(keys), len(fields)) + index + keys + data

def psarc(path):
    entries = [(b"\0" * 16, path.encode()), (hashlib.md5(path.encode()).digest(), b"x" * 64)]
    head = 32 + (30 + 2) * len(entries)
    toc = sizes = body = b""
    for i, (digest, raw) in enumerate(entries):
        block = min(zlib.compress(raw, 9), raw, key=len)
        toc += digest + struct.pack(">I", i) + len(raw).to_bytes(5, "big") + (head + len(body)).to_bytes(5, "big")
        sizes += struct.pack(">H", len(block)); body += block
    return struct.pack(">4sHH4sIIIII", b"PSAR", 1, 4, b"zlib", head, 30, len(entries), 65536, 2) + toc + sizes + body

def make(title, lists):
    usr = Path(title) / "USRDIR"
    usr.mkdir(parents=True)
    (usr.parent / "PARAM.SFO").write_bytes(param_sfo({
        "TITLE_ID": "NPUA80918", "CATEGORY": "HG", "TITLE": "God of War: Ascension",
        "VERSION": "01.00", "APP_VER": "01.12", "PS3_SYSTEM_VER": "04.3100"}))
    for n, _ in FILES:
        (usr / n).write_bytes(psarc(f"/m10/{n.lower()}.txt"))
    if lists:
        for n, b in LISTS.items():
            (usr / n).write_bytes(b)

if __name__ == "__main__":
    # ARCHIVES e LOCALIZED_ARCHIVES: o hash do Ascension-R e' do arquivo duas vezes
    # (primeiros e ultimos 64 KiB); confere que as listas sao as do jogo.
    assert hashlib.sha256(LISTS["ARCHIVES"] * 2).hexdigest().startswith("3cd1c8d2e99b22eb")
    assert hashlib.sha256(LISTS["LOCALIZED_ARCHIVES"] * 2).hexdigest().startswith("85e282189821cd6f")
    if sys.argv[1] == "--sums":
        print("".join(hashlib.sha256(b).hexdigest()[:16] + " " for b in LISTS.values()), end="")
    else:
        make(sys.argv[1], "--lists" in sys.argv)
