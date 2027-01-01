#!/usr/bin/env python3
"""Roda o port arm64 com o ELF e SEM os dados do jogo, e relata ate' onde foi.

Isso prova (ou desmente) o que um build sozinho nao prova: que o codigo PPU
traduzido executa em arm64, que o HLE responde e que o backend Metal inicia com
tradutor de shader. Nao prova imagem: sem os PSARC o jogo nao tem o que desenhar.
O ponto esperado e' o jogo procurar USRDIR/ARCHIVES, nao achar e abortar por
conta propria. Chegar la' e' sucesso; morrer antes, nao.
"""
import argparse, os, re, signal, struct, subprocess, sys, tempfile, time
from pathlib import Path

ENV = {  # gowa-pc/scripts/run.sh; os mesmos do app iOS
    "SPU_INTERP_UNLIFTED": "1", "SPURS_PM_OWNS_READY": "1", "GCM_SEMA_ACQUIRE": "1",
    "GCM_PARK_RESYNC_MS": "2000000000", "GCM_FLIP_MIN_MS": "250", "GCM_FLIP_PACE_WINDOW": "3",
    "SPURS_KERN_THREADS": "6", "SPURS_KERN_PARALLEL": "7,13,14,15,16",
    "SPURS_KERN_BUSY_RERUN": "1", "SPURS_KERN_IDLE_SHIFT": "0",
    "PS3RECOMP_METAL_HEADLESS": "1", "PS3RECOMP_METAL_BC_DECODE": "1",
    "SDL_AUDIODRIVER": "dummy",
}

DATA = r"\[fs\] open FAIL guest='[^']*USRDIR/ARCHIVES'"

def param_sfo(fields):
    """PARAM.SFO minimo, so com campos de texto."""
    keys = data = index = b""
    for name, value in sorted(fields.items()):
        raw = value.encode() + b"\0"
        index += struct.pack("<HHIII", len(keys), 0x0204, len(raw), len(raw), len(data))
        keys += name.encode() + b"\0"
        data += raw
    keys += b"\0" * (-len(keys) % 4)
    k = 20 + len(index)
    return struct.pack("<4sIIII", b"\0PSF", 0x101, k, k + len(keys), len(fields)) + index + keys + data

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--seconds", type=int, default=45)
    a = ap.parse_args()
    root = Path(tempfile.mkdtemp(prefix="m10-"))
    title = root / "title"
    (title / "USRDIR").mkdir(parents=True)
    (title / "PARAM.SFO").write_bytes(param_sfo({
        "TITLE_ID": "NPUA80918", "CATEGORY": "HG", "TITLE": "God of War: Ascension",
        "VERSION": "01.00", "APP_VER": "01.12", "PS3_SYSTEM_VER": "04.3100"}))
    for link in (root / "bdvd/PS3_GAME", root / "hdd0/game/NPUA80918"):
        link.parent.mkdir(parents=True)
        link.symlink_to(title)
    (root / "hdd1").mkdir()
    env = dict(os.environ, **ENV, PS3_VFS_ROOT=str(root / "bdvd"), PS3_HDD0_ROOT=str(root / "hdd0"),
               PS3_HDD1_ROOT=str(root / "hdd1"), PS3_DEV_FLASH=str(root / "flash"),
               PS3_BOOT_PATH="/dev_hdd0/game/NPUA80918/USRDIR/GOWA.SELF")
    log = a.report / "boot.log"
    t0 = time.time()
    with log.open("wb") as out:
        p = subprocess.Popen([a.exe.resolve(), a.elf.resolve()], env=env, cwd=root, stdout=out, stderr=out)
        try:
            rc = p.wait(a.seconds)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait(); rc = None
    text = log.read_text(errors="replace")
    if rc is None:   state = f"ainda rodando aos {a.seconds}s (encerrado pelo teste)"
    elif rc < 0:     state = f"morreu por {signal.Signals(-rc).name} aos {time.time() - t0:.1f}s"
    else:            state = f"saiu com codigo {rc} aos {time.time() - t0:.1f}s"
    facts = [("processo", state)]
    for what, pat in (("entrada do jogo despachada", r"\[boot\] dispatching entry"),
                      ("Metal iniciado", r"\[RSX metal\] \w+ on .*"),
                      ("tipo do jogo", r"\[cellGame\] CATEGORY.*"),
                      ("cellGcm inicializado", r".*cellGcm.*[Ii]nit.*"),
                      ("SPURS", r".*[Ss]purs.*[Ii]nit.*"),
                      ("DXT", r"\[rsx engine/metal\] DXT.*"),
                      ("policy module do SPURS", r".*PM resolved.*"),
                      ("parou por falta dos dados", DATA)):
        m = re.search(pat, text)
        facts.append((what, m.group(0).strip()[:160] if m else "NAO apareceu no log"))
    summary = "### Boot sem dados do jogo\n\n" + "\n".join(f"- **{k}:** {v}" for k, v in facts) + "\n"
    (a.report / "boot-summary.md").write_text(summary)
    print(summary)
    print("--- fim do log ---\n" + "\n".join(text.splitlines()[-60:]))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f: f.write(summary)
    if not re.search(DATA, text):
        sys.exit("o boot nao chegou a procurar os dados do jogo")

if __name__ == "__main__":
    main()
