#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK_DIR="$ROOT/out/sdk-ios-src"
SDK_URL="https://github.com/andrewnakas/rexglue-skate3.git"
SDK_COMMIT="68d11470a0500f6b15f7426d90999ee73aba7b6c"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "Este passo precisa de macOS e Git." >&2
  exit 1
fi
for tool in git python3 cmake ninja xcode-select xcrun; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "Ferramenta ausente: $tool" >&2
    exit 1
  }
done
if [[ "$(xcode-select -p)" == *CommandLineTools* ]]; then
  echo "É necessário o Xcode completo com o SDK iphoneos." >&2
  exit 1
fi
xcrun --sdk iphoneos --show-sdk-path >/dev/null

if [[ -d "$SDK_DIR/.git" ]]; then
  current="$(git -C "$SDK_DIR" rev-parse HEAD)"
  if [[ "$current" != "$SDK_COMMIT" ]]; then
    echo "SDK existente está em $current; esperado $SDK_COMMIT. Remova out/sdk-ios-src para refazer." >&2
    exit 1
  fi
else
  if [[ -e "$SDK_DIR" ]]; then
    echo "Destino existe e não é o checkout esperado: $SDK_DIR" >&2
    exit 1
  fi
  mkdir -p "$SDK_DIR"
  git -C "$SDK_DIR" init
  git -C "$SDK_DIR" remote add origin "$SDK_URL"
  git -C "$SDK_DIR" fetch --depth 1 origin "$SDK_COMMIT"
  git -C "$SDK_DIR" checkout --detach FETCH_HEAD
  git -C "$SDK_DIR" submodule update --init --recursive
fi

python3 "$ROOT/tools/patch_sdk_ios_paths.py" --sdk "$SDK_DIR"
echo "ReXGlue iOS pronto em $SDK_DIR"
