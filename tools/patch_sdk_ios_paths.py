#!/usr/bin/env python3
"""Apply Wolverine's iOS paths and generic Vulkan defaults to pinned ReXGlue."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"
IOS_DOCUMENTS_DECLARATION = 'extern "C" const char* xowue2ios_documents_directory();\n'

OLD_APP_ROOT = """std::filesystem::path GetAppRootFolder() {
  auto folder = GetExecutableFolder();
"""
NEW_APP_ROOT = """std::filesystem::path GetAppRootFolder() {
#if defined(__APPLE__) && TARGET_OS_IPHONE
  // iOS app bundles are read-only. Resolve Files-visible Documents through
  // Foundation; HOME can be virtualized by app sideloaders.
  if (const char* documents = ::xowue2ios_documents_directory();
      documents && *documents) {
    const auto root = std::filesystem::path(documents);
    std::error_code error;
    std::filesystem::create_directories(root, error);
    if (!error) {
      return root;
    }
  }
#endif
  auto folder = GetExecutableFolder();
"""

OLD_LOG = """  if (log_file_cvar.empty()) {
    log_config.app_name = std::string(GetName());
    log_config.log_dir = (exe_dir / "logs").string();
  }
"""
NEW_LOG = """  if (log_file_cvar.empty()) {
    log_config.app_name = std::string(GetName());
#if REX_PLATFORM_IOS
    // The executable bundle is read-only; keep logs in Files-visible Documents.
    if (const char* documents = ::xowue2ios_documents_directory();
        documents && *documents) {
      log_config.log_dir = (std::filesystem::path(documents) / "logs").string();
    } else {
      log_config.log_dir = (user_data_root_ / "logs").string();
    }
#else
    log_config.log_dir = (exe_dir / "logs").string();
#endif
  }
"""

IOS_ARGUMENTS_START = "struct StoreBudgets {"
IOS_ARGUMENTS_END = "#endif  // REX_PLATFORM_IOS"
IOS_ARGUMENTS = r'''extern "C" const char* xowue2ios_documents_directory();

std::vector<std::string> BuildIOSArguments() {
  const char* home = std::getenv("HOME");
  const char* app_documents = xowue2ios_documents_directory();
  const std::filesystem::path documents =
      app_documents && *app_documents
          ? std::filesystem::path(app_documents)
          : (std::filesystem::path(home && *home ? home : ".") / "Documents");
  std::vector<std::string> args = {
      "--log_flush_interval=1",
      "--log_flush_level=warn",
      "--log_level=info",
      // MoltenVK on iOS does not expose geometry shaders or non-solid fill.
      // ReXGlue's generic Vulkan backend has fallback paths for both.
      "--vulkan_require_geometry_shader=false",
      "--vulkan_require_fill_mode_non_solid=false",
      "--vulkan_require_vertex_pipeline_stores_and_atomics=false",
      "--vulkan_log_debug_messages=false",
      // Keep the iOS MoltenVK present path used by the pinned runtime.
      "--vulkan_mvk_present_with_command_buffer=true",
      // This SDK fork's stock iOS profile enables Skate 3's native scene
      // renderer and suppresses portions of the emulated Xenos draws. Wolverine
      // has no Skate 3 scene renderer, so leave every draw on the guest path.
      // FSI caused a clear gameplay regression (build 37); use the
      // proven host framebuffer path with the game-level UE3 tiling fix.
      "--render_target_path_vulkan=fbo",
      // Build 48 confirmed the imported 512 MiB physical-memory alias is active.
      // UE3 streams and rewrites vertex/texture data while deferred draws are
      // pending. Zero-copy UploadRanges only re-arms watches, not snapshots.
      // Restore the reference staged-copy route; keep other GPU settings fixed.
      "--vulkan_alias_guest_shared_memory=false",
      "--skate3_native_render_scene=false",
      "--native_render_suppress_emulated_draws=false",
      "--native_render_suppress_mode=0",
      // Memory pressure was moderate, but aggressive 256/320 MiB evictions
      // can thrash streamed UE3 scene textures when the camera turns. Keep
      // more resident pages without touching guest texture addresses.
      "--texture_cache_memory_limit_soft=384",
      "--texture_cache_memory_limit_hard=512",
      "--texture_cache_memory_limit_soft_lifetime=45",
      "--texture_cache_memory_limit_render_to_texture=32",
      // Compile only persisted, known FBO pipelines before guest execution.
      // Cap the iPhone pipeline workers to protect peak GPU/RAM use.
      "--vulkan_pipeline_creation_threads=2",
      "--vulkan_allow_inexact_rt_transfers=false",
      // Build 47 A/B: camera-corruption frames reused Vulkan bindings and
      // transient descriptors. Default to correctness first, with the
      // faster strategy accessible as an EXPERIMENTAL in-app option.
      "--vulkan_reuse_transient_texture_descriptors=false",
      "--vulkan_reuse_unchanged_draw_bindings=false",
      "--vulkan_skip_inert_no_pixel_draws=false",
      "--resolution_scale=1",
      "--draw_resolution_scale_x=1",
      "--draw_resolution_scale_y=1",
      "--vsync=true",
      "--vulkan_allow_present_mode_immediate=false",
      "--vulkan_allow_present_mode_mailbox=false",
      "--audio_device_channels=2",
      "--audio_device_sample_frames=512",
  };

  // The Wolverine app supplies game_data_root, user_data_root, cache_root,
  // and log_file through its ReXApp path hook. Do not inject Skate 3's
  // renderer, scene suppressor, pacing, or content-pack settings here.
  return ApplyArgumentFileOverrides(std::move(args), documents / "user" / "ios_args.txt",
                                    "ios_args");
}
'''

OLD_IOS_STDERR = '''    const char* home_dir = std::getenv("HOME");
    const std::filesystem::path stderr_path =
        std::filesystem::path(home_dir ? home_dir : ".") / "Documents" / "stderr.log";
'''
NEW_IOS_STDERR = '''    const char* home_dir = std::getenv("HOME");
    const char* app_documents = xowue2ios_documents_directory();
    const std::filesystem::path documents =
        app_documents && *app_documents
            ? std::filesystem::path(app_documents)
            : (std::filesystem::path(home_dir ? home_dir : ".") / "Documents");
    const std::filesystem::path stderr_path = documents / "XOWUE2iOS-stderr.log";
'''

OLD_TOUCH_ACTIVE = '''bool TouchControlsActive() {
  return REXCVAR_GET(touch_controls) && !g_physical_controller.load(std::memory_order_relaxed);
}'''
NEW_TOUCH_ACTIVE = '''bool TouchControlsActive() {
  // On iOS, combine touchscreen controls with a connected gamepad. InputSystem
  // merges the independent driver states, so plugging in a controller must not
  // hide the only visible touchscreen HUD or disable touch input.
  return REXCVAR_GET(touch_controls);
}'''

OLD_TOUCH_CONTROLLER_LOG = '''    REXLOG_WARN("touch: physical controller {}; on-screen controls {}",
                connected ? "connected" : "disconnected", connected ? "hidden" : "shown");'''
OLD_INVALID_CALL_CONTEXT = """    std::string backtrace;
    if (Runtime* runtime = Runtime::instance()) {
      if (rex::memory::Memory* mem = runtime->memory()) {
        uint32_t sp = ctx.r1.u32;"""
NEW_INVALID_CALL_CONTEXT = """    std::string backtrace;
    std::string instruction_window;
    if (Runtime* runtime = Runtime::instance()) {
      if (rex::memory::Memory* mem = runtime->memory()) {
        const uint32_t callsite = static_cast<uint32_t>(ctx.lr) - 4;
        for (int32_t delta = -20; delta <= 8; delta += 4) {
          const uint32_t address = callsite + static_cast<uint32_t>(delta);
          if (auto* word = mem->TranslateVirtual(address)) {
            instruction_window += fmt::format(" [{:08X}]={:08X}", address,
                                              memory::load_and_swap<uint32_t>(word));
          }
        }
        uint32_t sp = ctx.r1.u32;"""

OLD_INVALID_CALL_LOG = """        backtrace.empty() ? " (none)" : backtrace.c_str());"""
NEW_INVALID_CALL_LOG = """        backtrace.empty() ? " (none)" : backtrace.c_str());
    REXCPU_ERROR("Invalid call PPC words: {}",
                 instruction_window.empty() ? " (unavailable)" : instruction_window.c_str());"""

NEW_TOUCH_CONTROLLER_LOG = '''    REXLOG_WARN("touch: physical controller {}; on-screen controls remain enabled",
                connected ? "connected" : "disconnected");'''


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label} anchor differs; expected once, found {count}")
    return source.replace(old, new, 1)


def replace_ios_arguments(source: str) -> str:
    if IOS_ARGUMENTS in source:
        return source
    start = source.find(IOS_ARGUMENTS_START)
    if start < 0:
        # Cached SDK already has a previous Wolverine argument block.
        start = source.find(IOS_DOCUMENTS_DECLARATION + "\nstd::vector<std::string> BuildIOSArguments()")
    if start < 0:
        raise RuntimeError("iOS argument block start differs; refusing to patch unknown SDK")
    end = source.find(IOS_ARGUMENTS_END, start)
    if end < 0:
        raise RuntimeError("iOS argument block end differs; refusing to patch unknown SDK")
    source = source[:start] + IOS_ARGUMENTS + source[end:]
    return source


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    commit = subprocess.check_output(
        ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != SDK_COMMIT:
        parser.error(f"SDK revision must be {SDK_COMMIT}; got {commit}")

    filesystem_source = sdk / "src/core/filesystem_posix.cpp"
    filesystem_text = filesystem_source.read_text(encoding="utf-8")
    if IOS_DOCUMENTS_DECLARATION not in filesystem_text:
        namespace_anchor = "namespace rex {\n"
        if filesystem_text.count(namespace_anchor) != 1:
            parser.error("filesystem_posix.cpp namespace anchor differs; refusing to patch unknown SDK")
        filesystem_text = filesystem_text.replace(
            namespace_anchor, IOS_DOCUMENTS_DECLARATION + "\n" + namespace_anchor, 1
        )
    filesystem_source.write_text(
        replace_once(filesystem_text, OLD_APP_ROOT, NEW_APP_ROOT, "filesystem_posix.cpp"),
        encoding="utf-8",
        newline="",
    )

    app_source = sdk / "src/ui/rex_app.cpp"
    app_text = app_source.read_text(encoding="utf-8")
    if IOS_DOCUMENTS_DECLARATION not in app_text:
        namespace_anchor = "namespace rex {\n"
        if app_text.count(namespace_anchor) != 1:
            parser.error("rex_app.cpp namespace anchor differs; refusing to patch unknown SDK")
        app_text = app_text.replace(
            namespace_anchor, IOS_DOCUMENTS_DECLARATION + "\n" + namespace_anchor, 1
        )
    if "#include <cstdlib>" not in app_text:
        include_anchor = "#include <rex/rex_app.h>\n"
        if include_anchor not in app_text:
            parser.error("rex_app.cpp include anchor differs; refusing to patch unknown SDK")
        app_text = app_text.replace(
            include_anchor, "#include <rex/rex_app.h>\n\n#include <cstdlib>\n", 1
        )
    app_text = replace_once(app_text, OLD_LOG, NEW_LOG, "rex_app.cpp")
    app_source.write_text(app_text, encoding="utf-8", newline="")

    arguments_source = sdk / "src/ui/windowed_app_main_sdl.cpp"
    arguments_text = arguments_source.read_text(encoding="utf-8")
    arguments_text = replace_ios_arguments(arguments_text)
    arguments_text = replace_once(
        arguments_text, OLD_IOS_STDERR, NEW_IOS_STDERR, "iOS stderr path"
    )
    arguments_source.write_text(arguments_text, encoding="utf-8", newline="")

    # Make the existing bounded resolve-decision diagnostic available in the
    # unsigned Release build as well. No logging until the user arms it.
    command_source = sdk / "src/graphics/vulkan/command_processor.cpp"
    command_text = command_source.read_text(encoding="utf-8")
    command_text = replace_once(
        command_text,
        '''    .range(0, 10000)
    .lifecycle(rex::cvar::Lifecycle::kHotReload)
    .debug_only();

REXCVAR_DEFINE_INT32(vulkan_debug_log_team_profile_background_draws_remaining''',
        '''    .range(0, 10000)
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

REXCVAR_DEFINE_INT32(vulkan_debug_log_team_profile_background_draws_remaining''',
        "Wolverine release resolve decision diagnostics",
    )
    command_source.write_text(command_text, encoding="utf-8", newline="")

    # Confirm the actual shared-memory backend, not merely a requested CVar.
    shared_source = sdk / "src/graphics/vulkan/shared_memory.cpp"
    shared_text = shared_source.read_text(encoding="utf-8")
    shared_text = replace_once(
        shared_text,
        '''  // The first usage will likely be uploading.
  last_usage_ = Usage::kTransferDestination;''',
        '''  REXGPU_INFO("Wolverine shared memory: alias_requested={} alias_active={} staging_uploads={}",
              REXCVAR_GET(vulkan_alias_guest_shared_memory),
              buffer_aliases_guest_memory_, !buffer_aliases_guest_memory_);
  // The first usage will likely be uploading.
  last_usage_ = Usage::kTransferDestination;''',
        "Wolverine shared memory backend log",
    )
    shared_source.write_text(shared_text, encoding="utf-8", newline="")

    # The input system merges the physical and touch driver state. The pinned
    # SDK hides its overlay whenever a controller connects; Wolverine keeps
    # touch controls available on iPhone so the host HUD and touch input stay
    # usable with a USB-C or Bluetooth controller attached.
    touch_source = sdk / "src/input/touch/touch_input_driver.cpp"
    touch_text = touch_source.read_text(encoding="utf-8")
    touch_text = replace_once(touch_text, OLD_TOUCH_ACTIVE, NEW_TOUCH_ACTIVE,
                              "iOS touch/gamepad coexistence")
    touch_text = replace_once(touch_text, OLD_TOUCH_CONTROLLER_LOG,
                              NEW_TOUCH_CONTROLLER_LOG,
                              "touch/gamepad diagnostic wording")
    touch_source.write_text(touch_text, encoding="utf-8", newline="")

    # Record guest instructions around a null indirect call. The XEX is already
    # mapped, so these PPC words identify the callsite without dumping game data.
    dispatcher_source = sdk / "src/system/function_dispatcher.cpp"
    dispatcher_text = dispatcher_source.read_text(encoding="utf-8")
    dispatcher_text = replace_once(
        dispatcher_text, OLD_INVALID_CALL_CONTEXT, NEW_INVALID_CALL_CONTEXT,
        "invalid-call caller instruction window"
    )
    dispatcher_text = replace_once(
        dispatcher_text, OLD_INVALID_CALL_LOG, NEW_INVALID_CALL_LOG,
        "invalid-call instruction log"
    )
    dispatcher_source.write_text(dispatcher_text, encoding="utf-8", newline="")

    print("Wolverine iOS paths, fresh logs, touch HUD, and PPC callsite diagnostics applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
