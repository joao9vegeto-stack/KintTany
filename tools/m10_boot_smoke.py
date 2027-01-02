#!/usr/bin/env python3
"""Roda o port com o ELF e uma pasta de jogo SINTETICA, e relata ate' onde foi.

Isso prova (ou desmente) o que um build sozinho nao prova: que o codigo PPU
traduzido executa, que o HLE responde, que o backend Metal inicia e que o jogo
chega a montar o video. Nao prova imagem: os PSARC sinteticos nao tem o que
desenhar. O ponto esperado e' o jogo registrar os buffers de video, pedir o
R_FX.WAD, nao achar e encerrar por conta propria, sem morrer por sinal.
O caminho imita o tamanho dos do LiveContainer, que ja' estourou um buffer.
"""
import argparse, os, re, signal, subprocess, sys, tempfile, time
from pathlib import Path
from m10_fake_game import make

ENV = {  # gowa-pc/scripts/run.sh; os mesmos do app iOS
    "SPU_INTERP_UNLIFTED": "1", "SPURS_PM_OWNS_READY": "1", "GCM_SEMA_ACQUIRE": "1",
    "GCM_PARK_RESYNC_MS": "2000000000", "GCM_FLIP_MIN_MS": "250", "GCM_FLIP_PACE_WINDOW": "3",
    "SPURS_KERN_THREADS": "6", "SPURS_KERN_PARALLEL": "7,13,14,15,16",
    "SPURS_KERN_BUSY_RERUN": "1", "SPURS_KERN_IDLE_SHIFT": "0",
    "PS3RECOMP_METAL_HEADLESS": "1", "PS3RECOMP_METAL_BC_DECODE": "1",
    "SDL_AUDIODRIVER": "dummy",
}

REACHED = r"\[cellGcmSys\] SetDisplayBuffer\(id=2.*"
WANTS = r"\[fs\] open FAIL guest='[^']*R_FX\.WAD'"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--elf", type=Path, required=True)
    ap.add_argument("--report", type=Path, required=True)
    ap.add_argument("--seconds", type=int, default=45)
    a = ap.parse_args()
    root = Path(tempfile.mkdtemp(prefix="m10-")) / ("A" * 36) / "Documents/Data/Application" / ("B" * 36) / "vfs"
    title = root / "title"
    make(title, True)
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
                      ("cellGcm inicializado", r"\[cellGcmSys\] Init.*"),
                      ("SPURS", r".*[Ss]purs.*[Ii]nit.*"),
                      ("DXT", r"\[rsx engine/metal\] DXT.*"),
                      ("policy module do SPURS", r".*PM resolved.*"),
                      ("buffers de video registrados", REACHED),
                      ("pediu conteudo real", WANTS),
                      ("encerrou por conta propria", r".*the title ended itself|.*sys_process_exit\(code.*")):
        m = re.search(pat, text)
        facts.append((what, m.group(0).strip()[:160] if m else "NAO apareceu no log"))
    summary = "### Boot com arquivos sinteticos\n\n" + "\n".join(f"- **{k}:** {v}" for k, v in facts) + "\n"
    (a.report / "boot-summary.md").write_text(summary)
    print(summary)
    print("--- fim do log ---\n" + "\n".join(text.splitlines()[-60:]))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as f: f.write(summary)
    if rc is not None and rc < 0:
        sys.exit("o boot morreu por sinal")
    for what, pat in (("registrar os buffers de video", REACHED), ("pedir o R_FX.WAD", WANTS)):
        if not re.search(pat, text):
            sys.exit("o boot nao chegou a " + what)

if __name__ == "__main__":
    main()
