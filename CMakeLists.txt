cmake_minimum_required(VERSION 3.25)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "iOS")
    message(FATAL_ERROR "XOWUE2iOS must be configured with CMAKE_SYSTEM_NAME=iOS.")
endif()
if(NOT CMAKE_OSX_DEPLOYMENT_TARGET)
    set(CMAKE_OSX_DEPLOYMENT_TARGET "26.0" CACHE STRING "Minimum iOS deployment target")
endif()

project(XOWUE2iOS LANGUAGES C CXX OBJCXX)
set(CMAKE_CXX_STANDARD 23)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_OBJCXX_STANDARD 23)
set(CMAKE_OBJCXX_STANDARD_REQUIRED ON)

set(REXSDK_DIR "${CMAKE_CURRENT_SOURCE_DIR}/out/sdk-ios-src" CACHE PATH "Pinned ReXGlue SDK source")
set(REXGLUE_USE_SDL ON CACHE BOOL "" FORCE)
set(REXGLUE_USE_VULKAN ON CACHE BOOL "" FORCE)
set(REXGLUE_USE_D3D12 OFF CACHE BOOL "" FORCE)
set(REXGLUE_RUNTIME_STATIC ON CACHE BOOL "" FORCE)
set(REXGLUE_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(REXGLUE_ENABLE_TRACY OFF CACHE BOOL "" FORCE)
set(REXGLUE_ENABLE_PERF_COUNTERS OFF CACHE BOOL "" FORCE)
set(REXGLUE_IOS_MOLTENVK_STATIC_LIB "" CACHE FILEPATH "Static iOS MoltenVK library")
set(XOWUE2IOS_EXPECTED_XEX_SHA256 "" CACHE STRING "SHA-256 of the XEX compiled into this IPA")
string(LENGTH "${XOWUE2IOS_EXPECTED_XEX_SHA256}" XOWUE2IOS_EXPECTED_XEX_SHA256_LENGTH)
if(NOT XOWUE2IOS_EXPECTED_XEX_SHA256_LENGTH EQUAL 64 OR
   NOT "${XOWUE2IOS_EXPECTED_XEX_SHA256}" MATCHES "^[0-9a-fA-F]+$")
    message(FATAL_ERROR "The IPA must be built with a verified 64-character XEX SHA-256.")
endif()

if(NOT EXISTS "${REXSDK_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "ReXGlue source tree missing. Run scripts/prepare-sdk-ios.sh first.")
endif()
if(NOT EXISTS "${REXGLUE_IOS_MOLTENVK_STATIC_LIB}")
    message(FATAL_ERROR "Set REXGLUE_IOS_MOLTENVK_STATIC_LIB to the ios-arm64 libMoltenVK.a.")
endif()

# Spatial CAS/FSR1 shaders are precompiled SPIR-V; keep presenter ABI consistent.
add_compile_definitions(REX_HAS_FIDELITYFX_SDK=1)
add_subdirectory("${REXSDK_DIR}" "${CMAKE_CURRENT_BINARY_DIR}/rexglue-sdk")

set(XOWUE_GENERATED_DIR "${CMAKE_CURRENT_SOURCE_DIR}/generated/default")
if(NOT EXISTS "${XOWUE_GENERATED_DIR}/sources.cmake")
    message(FATAL_ERROR "Generated sources are missing. Run tools/codegen_macos.py first.")
endif()
include("${XOWUE_GENERATED_DIR}/sources.cmake")
if(NOT GENERATED_SOURCES)
    message(FATAL_ERROR "ReXGlue sources.cmake did not define GENERATED_SOURCES.")
endif()

add_executable(xowue2ios
    src/main.cpp
    src/wolverine_app.mm
    src/wolverine_engine.cpp
    src/wolverine_haptics.mm
    src/wolverine_display.mm
    src/wolverine_metal_spatial.mm
    ${GENERATED_SOURCES}
)
target_include_directories(xowue2ios PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}"
    "${CMAKE_CURRENT_SOURCE_DIR}/src"
    "${XOWUE_GENERATED_DIR}"
    "${XOWUE_GENERATED_DIR}/.."
)
target_link_libraries(xowue2ios PRIVATE rex::runtime)
rexglue_configure_target(xowue2ios)

# Preserve registration-only translation units in the static runtime archive.
target_link_options(xowue2ios PRIVATE "LINKER:-force_load,$<TARGET_FILE:rexruntime>")
set_source_files_properties(src/wolverine_haptics.mm src/wolverine_display.mm src/wolverine_metal_spatial.mm PROPERTIES COMPILE_OPTIONS "-fobjc-arc")
target_link_libraries(xowue2ios PRIVATE "-framework CoreGraphics" "-framework UIKit" "-framework Foundation" "-framework CoreHaptics" "-framework QuartzCore" "-framework Metal" "-framework MetalFX")
# Optional PGO training/use are mutually exclusive. Instrument only AOT
# sources; normal release builds remain uninstrumented.
option(XOWUE2IOS_PGO_GENERATE "Collect a real device PGO profile" OFF)
set(XOWUE2IOS_PGO_PROFILE "" CACHE FILEPATH "Merged LLVM instrumentation profile")
if(XOWUE2IOS_PGO_GENERATE AND XOWUE2IOS_PGO_PROFILE)
    message(FATAL_ERROR "Choose PGO training or use, not both")
endif()
if(XOWUE2IOS_PGO_GENERATE)
    set_property(SOURCE ${GENERATED_SOURCES} APPEND PROPERTY COMPILE_OPTIONS "-fprofile-instr-generate")
    target_link_options(xowue2ios PRIVATE "-fprofile-instr-generate")
    target_compile_definitions(xowue2ios PRIVATE XOWUE2IOS_PGO_TRAINING=1)
elseif(XOWUE2IOS_PGO_PROFILE)
    if(NOT EXISTS "${XOWUE2IOS_PGO_PROFILE}")
        message(FATAL_ERROR "PGO profile missing")
    endif()
    set_property(SOURCE ${GENERATED_SOURCES} APPEND PROPERTY COMPILE_OPTIONS
        "-fprofile-instr-use=${XOWUE2IOS_PGO_PROFILE}" "-Werror=profile-instr-out-of-date" "-Werror=profile-instr-unprofiled")
endif()

target_compile_definitions(xowue2ios PRIVATE
    XOWUE2IOS_EXPECTED_XEX_SHA256="${XOWUE2IOS_EXPECTED_XEX_SHA256}"
)

if(DEFINED ENV{GITHUB_RUN_NUMBER} AND "$ENV{GITHUB_RUN_NUMBER}" MATCHES "^[0-9]+$")
    set(XOWUE2IOS_BUILD_NUMBER "$ENV{GITHUB_RUN_NUMBER}")
else()
    set(XOWUE2IOS_BUILD_NUMBER "1")
endif()

set(XOWUE_IOS_BUNDLE_ID "com.joaovegeto.xowue2ios" CACHE STRING "iOS bundle identifier")
set_target_properties(xowue2ios PROPERTIES
    MACOSX_BUNDLE TRUE
    MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/ios/Info.plist.in"
    MACOSX_BUNDLE_BUNDLE_NAME "XOWUE2iOS"
    MACOSX_BUNDLE_GUI_IDENTIFIER "${XOWUE_IOS_BUNDLE_ID}"
    MACOSX_BUNDLE_EXECUTABLE_NAME "xowue2ios"
    MACOSX_BUNDLE_SHORT_VERSION_STRING "0.1.0"
    MACOSX_BUNDLE_BUNDLE_VERSION "${XOWUE2IOS_BUILD_NUMBER}"
    XCODE_ATTRIBUTE_PRODUCT_BUNDLE_IDENTIFIER "${XOWUE_IOS_BUNDLE_ID}"
    XCODE_ATTRIBUTE_TARGETED_DEVICE_FAMILY "1,2"
)
