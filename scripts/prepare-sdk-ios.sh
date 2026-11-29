#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK_DIR="$ROOT/out/sdk-ios-src"
SDK_URL="https://github.com/andrewnakas/rexglue-skate3.git"
SDK_COMMIT="68d11470a0500f6b15f7426d90999ee73aba7b6c"
FFMPEG_PATH="thirdparty/FFmpeg"
FFMPEG_URL="https://github.com/wmarti/FFmpeg.git"
FFMPEG_BRANCH="xenia-ffmpeg-canary-full"
# The SDK gitlink points at a commit removed from the FFmpeg remote. Pin the
# reachable branch tip that retains Xenia's XMA decoder and Apple Silicon config.
FFMPEG_COMMIT="0604b464c7cb4ebc94940cf1f324a3b26b87717c"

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
fi

# Keep the SDK's other dependencies at the exact gitlinks recorded by ReXGlue.
# FFmpeg is cloned from its advertised branch directly because Git's submodule
# --remote lookup cannot resolve that branch in this SDK checkout.
while IFS=' ' read -r _ path; do
  [[ "$path" == "$FFMPEG_PATH" ]] && continue
  git -C "$SDK_DIR" submodule update --init --recursive -- "$path"
done < <(git -C "$SDK_DIR" config -f .gitmodules --get-regexp '^submodule\..*\.path$')

FFMPEG_DIR="$SDK_DIR/$FFMPEG_PATH"
if [[ -e "$FFMPEG_DIR/.git" ]]; then
  git -C "$SDK_DIR" submodule deinit -f -- "$FFMPEG_PATH"
elif [[ -d "$FFMPEG_DIR" ]]; then
  rmdir "$FFMPEG_DIR"
fi
git -C "$SDK_DIR" submodule init -- "$FFMPEG_PATH"
git clone --depth 1 --single-branch --branch "$FFMPEG_BRANCH" \
  "$FFMPEG_URL" "$FFMPEG_DIR"
ffmpeg_actual="$(git -C "$FFMPEG_DIR" rev-parse HEAD)"
if [[ "$ffmpeg_actual" != "$FFMPEG_COMMIT" ]]; then
  echo "FFmpeg mudou: encontrado $ffmpeg_actual; esperado $FFMPEG_COMMIT." >&2
  exit 1
fi

python3 "$ROOT/tools/patch_sdk_ios_paths.py" --sdk "$SDK_DIR"
echo "ReXGlue iOS pronto em $SDK_DIR (FFmpeg $FFMPEG_COMMIT)"
