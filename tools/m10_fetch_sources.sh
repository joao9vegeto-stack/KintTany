#!/usr/bin/env bash
# Baixa as fontes nos commits fixados pelo workflow e aplica os patches M10.
set -euo pipefail
mkdir -p report deps bin
get() {
  git init -q "$3"; git -C "$3" remote add origin "https://github.com/$1"
  git -C "$3" fetch -q --depth 1 origin "$2"; git -C "$3" checkout -q FETCH_HEAD
}
get RichardFontoura/ps3recomp "$PS3RECOMP_REF" ps3recomp
get RichardFontoura/gowa-pc "$GOWA_PC_REF" gowa-pc
get KhronosGroup/glslang "$GLSLANG_REF" deps/glslang
get KhronosGroup/SPIRV-Cross "$SPIRV_CROSS_REF" deps/SPIRV-Cross
git -C ps3recomp apply "$PWD/.github/patches/m10/ps3recomp.patch"
git -C gowa-pc apply "$PWD/.github/patches/m10/gowa-pc.patch"
pip install -q -r ps3recomp/requirements.txt pillow
command -v ninja >/dev/null || brew install ninja
# scripts/lift.sh usa nproc, que o macOS nao tem.
printf '#!/bin/sh\nexec sysctl -n hw.ncpu\n' > bin/nproc; chmod +x bin/nproc
echo "$PWD/bin" >> "$GITHUB_PATH"
