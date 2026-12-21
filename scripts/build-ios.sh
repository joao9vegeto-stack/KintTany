#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SDK_DIR="$ROOT/out/sdk-ios-src"
MVK_DIR="$ROOT/out/moltenvk-ios"
MVK_TAG="v1.4.2"
# MoltenVK's iOS packaging target writes the static XCFramework under Package/Release.
MVK_LIB="$MVK_DIR/MoltenVK/Package/Release/MoltenVK/static/MoltenVK.xcframework/ios-arm64/libMoltenVK.a"
BUILD_DIR="$ROOT/out/ios-build"
FREETYPE_SOURCE_DIR="$ROOT/out/rexglue-host/_deps/freetype-src"
IPA_DIR="$ROOT/out/ipa"
IOS_DEPLOYMENT_TARGET="${XOWUE2IOS_IOS_DEPLOYMENT_TARGET:-26.0}"
BUILD_JOBS="${XOWUE2IOS_BUILD_JOBS:-2}"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "A compilação iOS precisa ser executada em macOS com Xcode." >&2
  exit 1
fi
for tool in python3 cmake ninja git xcrun; do
  command -v "$tool" >/dev/null 2>&1 || {
    echo "Ferramenta ausente: $tool" >&2
    exit 1
  }
done
command -v ccache >/dev/null 2>&1 || {
  echo "ccache não foi instalado pelo workflow iOS." >&2
  exit 1
}
export CCACHE_DIR="${CCACHE_DIR:-$HOME/Library/Caches/ccache}"
export CCACHE_BASEDIR="$ROOT"
export CCACHE_COMPILERCHECK=content
ccache -M 4G
ccache -o compression=true
ccache --show-stats
xcrun --sdk iphoneos --show-sdk-path >/dev/null
XOWUE2IOS_EXPECTED_XEX_SHA256="$(python3 "$ROOT/tools/verify_xex.py" --print-sha256 "$ROOT/game/default.xex")"
export XOWUE2IOS_EXPECTED_XEX_SHA256
python3 "$ROOT/tools/validate_xowue2_codegen_config.py"
# Cheap syntax preflight before an expensive cached AOT/iOS rebuild.
python3 -m py_compile \
  "$ROOT/tools/patch_wolverine_shader_preload.py" \
  "$ROOT/tools/patch_wolverine_save_diagnostics.py" \
  "$ROOT/tools/patch_wolverine_sdk.py" \
  "$ROOT/tools/patch_sdk_ios_paths.py" \
  "$ROOT/tools/patch_sdk_execution_fixes.py" \
  "$ROOT/tools/patch_wolverine_stability.py" \
  "$ROOT/tools/patch_wolverine_haptics.py" \
  "$ROOT/tools/patch_wolverine_performance.py" \
  "$ROOT/tools/patch_wolverine_frame_pipeline.py" \
  "$ROOT/tools/patch_wolverine_input_perf.py" \
  "$ROOT/tools/patch_wolverine_pass_uploads.py" \
  "$ROOT/tools/patch_wolverine_preferences.py" \
  "$ROOT/tools/patch_wolverine_sustained.py" \
  "$ROOT/tools/patch_wolverine_energy.py" \
  "$ROOT/tools/patch_wolverine_draw_cost.py"

if [[ ! -d "$SDK_DIR/.git" ]]; then
  "$ROOT/scripts/prepare-sdk-ios.sh"
fi
# Fail fast on independent iOS native modules BEFORE host codegen or MoltenVK.
# Use the real iPhoneOS SDK, Apple clang and the same ARC / fmt / logging flags
# as the final CMake target. No proprietary game code is needed for this check.
echo "Preflight: touch edge FIFO unit tests (host)"
TOUCH_TEST="$(mktemp -t xowue2ios-touch)"
xcrun clang++ -std=c++23 -O2 -I"$ROOT/src" "$ROOT/tests/touch_edge_buffer_test.cpp" -o "$TOUCH_TEST"
"$TOUCH_TEST"
rm -f "$TOUCH_TEST"
echo "Preflight: touch edge FIFO passed"
PASS_TEST="$(mktemp -t xowue2ios-pass)"
xcrun clang++ -std=c++23 -O2 -I"$ROOT/src" "$ROOT/tests/pass_access_test.cpp" -o "$PASS_TEST"
"$PASS_TEST"
rm -f "$PASS_TEST"
echo "Preflight: pass dependency tests passed"
SCENE_TEST="$(mktemp -t xowue2ios-scene)"
xcrun clang++ -std=c++23 -O2 -I"$ROOT/src" "$ROOT/tests/scene_policy_test.cpp" -o "$SCENE_TEST"
"$SCENE_TEST"
rm -f "$SCENE_TEST"
echo "Preflight: scene policy passed"
PACKAGE_TEST="$(mktemp -t xowue2ios-packages)"
xcrun clang++ -std=c++23 -O2 -I"$ROOT/src" "$ROOT/tests/package_test.cpp" -o "$PACKAGE_TEST"
"$PACKAGE_TEST"
rm -f "$PACKAGE_TEST"
python3 "$ROOT/tools/patch_wolverine_leaf_args.py"
echo "Preflight: native display and haptics syntax (iPhoneOS arm64)"
IOS_SYSROOT="$(xcrun --sdk iphoneos --show-sdk-path)"
for module in wolverine_display wolverine_haptics wolverine_metal_spatial; do
  xcrun --sdk iphoneos clang++ -fsyntax-only -x objective-c++ \
    -std=gnu++23 -arch arm64 -isysroot "$IOS_SYSROOT" \
    -miphoneos-version-min="$IOS_DEPLOYMENT_TARGET" -fobjc-arc -DNDEBUG \
    -DSPDLOG_COMPILED_LIB -DSPDLOG_FMT_EXTERNAL \
    -I"$SDK_DIR/include" \
    -I"$SDK_DIR/thirdparty/fmt/include" \
    -I"$SDK_DIR/thirdparty/spdlog/include" \
    "$ROOT/src/$module.mm"
done
echo "Preflight: native iOS modules passed"
python3 "$ROOT/tools/patch_xowue2ios_codegen.py" --sdk "$SDK_DIR"
# The cached Vulkan SDK may reference the Wolverine frame-cap CVar during
# host ARM64 codegen. Repair its storage BEFORE the host binary is linked.
python3 "$ROOT/tools/patch_wolverine_sdk.py" --sdk "$SDK_DIR" --host-preflight
# Validate new save-hook signatures against the EXACT pinned SDK before
# invoking any expensive macOS codegen or iOS builds (a 19-minute miss in 45).
python3 "$ROOT/tools/patch_wolverine_save_diagnostics.py" --sdk "$SDK_DIR" --check-only
# Catch SDK anchor drift before expensive recompilation.
python3 "$ROOT/tools/patch_wolverine_input_perf.py" --sdk "$SDK_DIR" --check-only
python3 "$ROOT/tools/patch_wolverine_pass_uploads.py" --sdk "$SDK_DIR" --check-only
python3 "$ROOT/tools/patch_wolverine_preferences.py" --sdk "$SDK_DIR" --check-only
python3 "$ROOT/tools/codegen_macos.py"
python3 "$ROOT/tools/validate_xowue2_codegen_config.py" --generated "$ROOT/generated/default"
if [[ ! -f "$FREETYPE_SOURCE_DIR/CMakeLists.txt" ]]; then
  echo "FreeType source ausente no cache macOS: $FREETYPE_SOURCE_DIR" >&2
  exit 1
fi
python3 "$ROOT/tools/patch_sdk_ios_paths.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_sdk_execution_fixes.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_sdk.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_shader_preload.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_save_diagnostics.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_stability.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_haptics.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_performance.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_frame_pipeline.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_input_perf.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_pass_uploads.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_preferences.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_sustained.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_energy.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_wolverine_draw_cost.py" --sdk "$SDK_DIR"
python3 "$ROOT/tools/patch_logan.py" --sdk "$SDK_DIR"

if [[ ! -f "$MVK_LIB" ]]; then
  mkdir -p "$MVK_DIR"
  if [[ ! -d "$MVK_DIR/MoltenVK/.git" ]]; then
    git clone --depth 1 --branch "$MVK_TAG" \
      https://github.com/KhronosGroup/MoltenVK.git "$MVK_DIR/MoltenVK"
  fi
  (cd "$MVK_DIR/MoltenVK" && ./fetchDependencies --ios && make ios)
fi
[[ -f "$MVK_LIB" ]] || {
  echo "MoltenVK não produziu $MVK_LIB" >&2
  exit 1
}

cmake -S "$ROOT" -B "$BUILD_DIR" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_SYSTEM_NAME=iOS \
  -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET="$IOS_DEPLOYMENT_TARGET" \
  -DCMAKE_OSX_SYSROOT=iphoneos \
  -DREXSDK_DIR="$SDK_DIR" \
  -DREXGLUE_IOS_MOLTENVK_STATIC_LIB="$MVK_LIB" \
  -DFETCHCONTENT_SOURCE_DIR_FREETYPE="$FREETYPE_SOURCE_DIR" \
  -DXOWUE2IOS_EXPECTED_XEX_SHA256="$XOWUE2IOS_EXPECTED_XEX_SHA256" \
  -DCMAKE_C_COMPILER_LAUNCHER=ccache \
  -DCMAKE_CXX_COMPILER_LAUNCHER=ccache \
  -DCMAKE_OBJCXX_COMPILER_LAUNCHER=ccache \
  -DXOWUE2IOS_PGO_GENERATE="${XOWUE2IOS_PGO_GENERATE:-OFF}" \
  -DXOWUE2IOS_PGO_PROFILE="${XOWUE2IOS_PGO_PROFILE:-}" \
  -DXOWUE_IOS_BUNDLE_ID=com.joaovegeto.xowue2ios
# Compile the hand-written app modules first, using actual configured Ninja
# targets. Catch app-side errors before rebuilding the bulk AOT objects.
echo "Preflight: configured app object targets"
ninja -C "$BUILD_DIR" -j "$BUILD_JOBS" \
  CMakeFiles/xowue2ios.dir/src/wolverine_display.mm.o \
  CMakeFiles/xowue2ios.dir/src/wolverine_haptics.mm.o \
  CMakeFiles/xowue2ios.dir/src/wolverine_metal_spatial.mm.o \
  CMakeFiles/xowue2ios.dir/src/wolverine_app.mm.o
cmake --build "$BUILD_DIR" --target xowue2ios --parallel "$BUILD_JOBS"
ccache --show-stats

APP="$BUILD_DIR/xowue2ios.app"
[[ -d "$APP" ]] || {
  echo "Bundle .app ausente após link: $APP" >&2
  exit 1
}
cp "$ROOT/ios/Logan.jpg" "$APP/Logan.jpg"
mkdir -p "$IPA_DIR"
python3 "$ROOT/tools/package_ipa.py" --app "$APP" --assets "$ROOT/ios/Assets.xcassets" --output "$IPA_DIR/XOWUE2iOS.ipa"
echo "IPA unsigned criada: $IPA_DIR/XOWUE2iOS.ipa"

