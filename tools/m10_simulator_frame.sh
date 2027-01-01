#!/usr/bin/env bash
# Abre o app no simulador com o titulo sintetico e confere, na foto da tela, a
# cor que o guest mandou limpar (0x204060). E' pixel na tela, nao contador.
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
SIMCTL_CHILD_M10_SMOKE_ELF="$ELF" xcrun simctl launch "$DEV" "$ID"
DATA=$(xcrun simctl get_app_container "$DEV" "$ID" data)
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
cp "$DATA/Documents/m10-log.txt" report/simulador.log || true
tail -40 report/simulador.log || true
xcrun simctl shutdown "$DEV" || true
[ $ok = 1 ] || { echo "o quadro do guest nao chegou 'a tela"; exit 1; }
echo "- **Simulador iOS:** a cor desenhada pelo guest (0x204060) apareceu na tela" | tee -a "$GITHUB_STEP_SUMMARY"
