#!/usr/bin/env bash
# Confere o executavel do iPhone: plataforma, dependencias e o que faltava nos
# builds antigos (tradutor de shader, interpretador SPU, camada do app).
set -euo pipefail
B=$1
xcrun vtool -show-build "$B" > report/platform.txt
grep -q 'platform IOS$' report/platform.txt
[ "$(lipo -archs "$B")" = arm64 ]
otool -L "$B" > report/dylibs.txt
if grep -E 'AppKit|/opt/homebrew|/usr/local' report/dylibs.txt; then echo "dependencia que nao existe no iPhone"; exit 1; fi
strings -a "$B" > strings.txt
nm "$B" > syms.txt
for s in rsx_metal_backend_set_ios_layer spvc_compiler_compile gowa_guest_main avcodec_send_packet ff_mpeg2video_decoder; do
  grep -q "$s" syms.txt || { echo "falta $s"; exit 1; }
done
grep -q SPU_INTERP_UNLIFTED strings.txt
if grep -q ASCENSION_SPU_NATIVE_ONLY strings.txt; then echo "bloqueio do interpretador SPU presente"; exit 1; fi
ls -la "$B"
