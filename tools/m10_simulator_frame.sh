#!/usr/bin/env bash
# Abre o app no simulador com uma pasta sintetica em Documentos, pelo caminho do
# usuario (detectar, conferir, montar, iniciar), e confere na foto da tela a cor
# que o guest mandou limpar (0x204060). E' pixel na tela, nao contador.
set -euo pipefail
EXE=$1; ELF=$PWD/$2; ID=com.joaopedro.ascensionrecomp.probe
APP=sim/AscensionRecompProbe.app; mkdir -p "$APP"
cp "$EXE" "$APP/AscensionRecompProbe"; cp ios/m10/Info.plist "$APP/Info.plist"
codesign -s - --force "$APP"
DEV=$(xcrun simctl list devices available -j | python3 -c '
import json,sys
d=json.load(sys.stdin)["devices"]
c=[(k,x["udid"]) for k,v in d.items() if "iOS" in k for x in v if x["name"].startswith("iPhone")]
print(sorted(c)[-1][1])')
xcrun simctl boot "$DEV"; xcrun simctl bootstatus "$DEV" >/dev/null
xcrun simctl install "$DEV" "$APP"
DATA=$(xcrun simctl get_app_container "$DEV" "$ID" data); DOCS=$DATA/Documents
mkdir -p "$DOCS"; cp "$ELF" "$DOCS/GOWA.ELF"
python3 tools/m10_fake_game.py "$DOCS/NPUA80918"
rm "$DOCS/NPUA80918/USRDIR/HECA.PSARC"                     # um que falta
# o que o build anterior deixava em Documentos, com um save dentro
mkdir -p "$DOCS/m10/hdd0/game" "$DOCS/m10/hdd0/home/00000001/savedata/S"
ln -s "$DOCS/NPUA80918" "$DOCS/m10/hdd0/game/NPUA80918"; echo save > "$DOCS/m10/hdd0/home/00000001/savedata/S/X"
SIMCTL_CHILD_M10_SMOKE_FOLDER=1 xcrun simctl launch "$DEV" "$ID"
ok=0
for i in $(seq 1 45); do
  sleep 4
  xcrun simctl io "$DEV" screenshot --type=png report/simulador.png >/dev/null 2>&1 || continue
  if python3 - <<'P'
from PIL import Image
im=Image.open("report/simulador.png").convert("RGB"); w,h=im.size
px=[im.getpixel((int(w*x),int(h*y))) for x in (.45,.5,.55) for y in (.45,.5,.55)]
print(im.size,px[4])
raise SystemExit(0 if all(abs(a-b)<=20 for p in px for a,b in zip(p,(0x20,0x40,0x60))) else 1)
P
  then ok=1; break; fi
done
sips -r 270 report/simulador.png --out report/simulador-deitado.png >/dev/null 2>&1 || true
cp "$DATA/Documents/m10-log.txt" report/simulador.log || true
tail -40 report/simulador.log || true
xcrun simctl shutdown "$DEV" || true
V="$DATA/Library/Application Support/AscensionRecomp/vfs"; T="$V/hdd0/game/NPUA80918"; L="$V/hdd0/game/NPUA80918-DATA/USRDIR"
check() { if "${@:2}"; then echo "ok: $1"; else echo "FALHOU: $1"; find "$V" | head -40; exit 1; fi; }
check "m10 saiu de Documentos" test ! -e "$DOCS/m10"
check "o save foi junto" test -f "$V/hdd0/home/00000001/savedata/S/X"
check "USRDIR montada" test -f "$T/USRDIR/GAME.PSARC"
check "PARAM.SFO montado" test -f "$T/PARAM.SFO"
check "disco aponta para o titulo" test -f "$V/bdvd/PS3_GAME/USRDIR/GAME.PSARC"
check "a pasta do usuario nao mudou" test ! -e "$DOCS/NPUA80918/USRDIR/ARCHIVES"
sums() { shasum -a 256 "$L/ARCHIVES" "$L/LOCALIZED_ARCHIVES" "$L/PATCHES" | cut -c1-16 | tr '\n' ' '; }
check "listas iguais 'as do jogo" test "$(sums)" = "$(python3 tools/m10_fake_game.py --sums)"
check "o aviso cita o arquivo que falta" grep -q 'dados: HECA.PSARC (falta)' report/simulador.log
[ $ok = 1 ] || { echo "o quadro do guest nao chegou 'a tela"; exit 1; }
echo "- **Simulador iOS:** a cor desenhada pelo guest (0x204060) apareceu na tela" | tee -a "$GITHUB_STEP_SUMMARY"
