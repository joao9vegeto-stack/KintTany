#!/usr/bin/env bash
# m10_configure_ios.sh <iphoneos|iphonesimulator> <build dir> <RECOMP_DIR>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
"$here/m10_build_ffmpeg.sh" "$1" "ffmpeg-$1" > "report/ffmpeg-$1.log" 2>&1 || { tail -40 "report/ffmpeg-$1.log"; exit 1; }
log="report/cmake-$(basename "$2").log"
cmake -S gowa-pc -B "$2" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET=16.0 -DCMAKE_OSX_SYSROOT="$1" \
  -DCMAKE_MACOSX_BUNDLE=OFF -DPS3RECOMP_DIR="$PWD/ps3recomp" \
  -DRECOMP_DIR="$PWD/$3" -DPS3RECOMP_SHADER_DEPS="$PWD/deps" \
  -DPS3RECOMP_FFMPEG_STATIC="$PWD/ffmpeg-$1" \
  -DGOWA_IOS_HOST="$PWD/ios/m10" -DGOWA_ELF_SHA256="$GOWA_ELF_SHA256" \
  -DGOWA_BUILD_ID="${GITHUB_SHA:0:9}-${GITHUB_RUN_NUMBER}" > "$log" 2>&1 || { tail -40 "$log"; exit 1; }
grep 'guest programs translated to MSL' "$log"
grep 'FFmpeg: *linked from' "$log"
