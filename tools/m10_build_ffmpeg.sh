#!/usr/bin/env bash
# m10_build_ffmpeg.sh <iphoneos|iphonesimulator|macosx|linux> <prefixo>
# FFmpeg estatico (LGPL) so com os decodificadores que cellVdec usa. Sem ele o
# jogo para no filme de abertura, que e' MPEG-2 e nenhum framework do iOS abre.
set -euo pipefail
VER=7.1.1; SHA=733984395e0dbbe5c046abda2dc49a5544e7e0e1e2366bba849222ae9e3a03b1
SDK=$1; mkdir -p "$2"; PREFIX=$(cd "$2" && pwd)
[ -f "$PREFIX/lib/libavcodec.a" ] && exit 0
W="$PREFIX/src"; mkdir -p "$W"; cd "$W"
curl -fsSL --retry 4 -o ffmpeg.tar.xz "https://ffmpeg.org/releases/ffmpeg-$VER.tar.xz"
echo "$SHA  ffmpeg.tar.xz" | { command -v sha256sum >/dev/null && sha256sum -c - || shasum -a 256 -c -; }
tar xf ffmpeg.tar.xz; cd "ffmpeg-$VER"
# No 7.1, h264 sozinho nao puxa aom_film_grain.o, que h2645_sei.o referencia.
printf '\nOBJS-$(CONFIG_H264_DECODER) += aom_film_grain.o\n' >> libavcodec/Makefile
case $SDK in
  iphoneos) MIN=-miphoneos-version-min=16.0 ;;
  iphonesimulator) MIN=-mios-simulator-version-min=16.0 ;;
  macosx) MIN=-mmacosx-version-min=13.0 ;;
  linux) MIN= ;;
esac
T=(--disable-x86asm)
[ "$SDK" = linux ] || T=(--enable-cross-compile --target-os=darwin --arch=arm64
  --sysroot="$(xcrun --sdk "$SDK" --show-sdk-path)" --cc="$(xcrun --sdk "$SDK" -f clang) -arch arm64"
  --extra-cflags="$MIN" --extra-ldflags="$MIN")
./configure --prefix="$PREFIX" "${T[@]}" --enable-static --disable-shared --enable-pic \
  --disable-everything --disable-autodetect --disable-programs --disable-doc --disable-debug \
  --disable-avformat --disable-avdevice --disable-avfilter --disable-swresample --disable-swscale --disable-network \
  --enable-decoder=mpeg2video,h264 > configure.out 2>&1 || { tail -20 configure.out ffbuild/config.log; exit 1; }
make -j"$(getconf _NPROCESSORS_ONLN)" > make.out 2>&1 || { grep -n 'error' make.out | head; tail -20 make.out; exit 1; }
make install > /dev/null
cp COPYING.LGPLv2.1 "$PREFIX/"; cd "$PREFIX"; rm -rf "$W"
ls -la lib/*.a
