#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <Foundation/Foundation.h>
#include <CommonCrypto/CommonDigest.h>
#include <UIKit/UIKit.h>
#include <SDL3/SDL.h>
#include <dispatch/dispatch.h>
#include <imgui.h>
#include <rex/cvar.h>
#include <rex/graphics/flags.h>
#include <rex/graphics/graphics_system.h>
#include <rex/input/touch_input_driver.h>
#include <rex/logging.h>
#include <rex/ui/imgui_dialog.h>
#include <rex/ui/imgui_drawer.h>
#include <rex/ui/overlay/simple_settings_overlay.h>

#include <array>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cfloat>
#include <cctype>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <memory>
#include <string>
#include <system_error>
#include <utility>
#include <vector>

#ifndef XOWUE2IOS_EXPECTED_XEX_SHA256
#define XOWUE2IOS_EXPECTED_XEX_SHA256 ""
#endif

// These settings are defined by the SDK touch driver and accessed here by
// their exported storage accessors.
REXCVAR_DECLARE(bool, touch_controls);
REXCVAR_DECLARE(double, touch_opacity);
REXCVAR_DECLARE(bool, vulkan_direct_resolve_fast32);
REXCVAR_DECLARE(int32_t, vulkan_gpu_timestamp_trace_frames);
REXCVAR_DECLARE(int32_t, resolution_scale);
REXCVAR_DECLARE(int32_t, draw_resolution_scale_x);
REXCVAR_DECLARE(int32_t, draw_resolution_scale_y);
REXCVAR_DECLARE(bool, vulkan_reuse_unchanged_draw_bindings);
REXCVAR_DECLARE(bool, vulkan_reuse_transient_texture_descriptors);
REXCVAR_DECLARE(bool, vulkan_skip_inert_no_pixel_draws);
REXCVAR_DECLARE(bool, menu_compact);

// The frame-cap cvar is defined by the SDK Vulkan command processor so
// both the host AOT code generator and the native iOS build link its storage.
REXCVAR_DECLARE(double, xowue2ios_guest_fps_cap);


REXCVAR_DEFINE_INT32(xowue2ios_scene_percent, 100, "XOWUE2iOS",
    "UE3 screen percentage, zero selects adaptive quality").range(0,100);
REXCVAR_DEFINE_BOOL(xowue2ios_cooperative_wait, false, "XOWUE2iOS",
    "Use bounded waits on sustained guest GPU polls");
extern "C" void xowue2ios_engine_preferences(int, bool, int);
extern "C" void xowue2ios_frame_sample(int, int);

static bool HighRefreshAvailable() {
  for (UIScene* scene in UIApplication.sharedApplication.connectedScenes) {
    if ([scene isKindOfClass:[UIWindowScene class]] &&
        scene.activationState == UISceneActivationStateForegroundActive)
      return ((UIWindowScene*)scene).screen.maximumFramesPerSecond >= 120;
  }
  return UIScreen.mainScreen.maximumFramesPerSecond >= 120;
}
static void PublishEnginePreferences(bool update_limit) {
  xowue2ios_engine_preferences(REXCVAR_GET(xowue2ios_scene_percent),
      REXCVAR_GET(xowue2ios_cooperative_wait),
      update_limit ? int(REXCVAR_GET(xowue2ios_guest_fps_cap)) : 0);
}

extern "C" void xowue2ios_phone_rumble(uint16_t, uint16_t);
extern "C" void xowue2ios_haptics_active(bool);
extern "C" void xowue2ios_loading_begin();
extern "C" void xowue2ios_loading_end();
extern "C" void xowue2ios_display_start();
extern "C" void xowue2ios_display_set_paint_rate(double fps);
extern "C" void xowue2ios_metal_probe();
extern "C" int xowue2ios_metal_probe_status();
extern "C" double xowue2ios_metal_probe_gpu_ms();
extern "C" void xowue2ios_display_stop();
#if XOWUE2IOS_PGO_TRAINING
extern "C" void __llvm_profile_set_filename(const char*);
extern "C" int __llvm_profile_write_file();
#endif

namespace {

// Written and read on the UI thread only. Restart-only controls must never
// change dependency tracking in the middle of an open render pass.
bool g_wolverine_guest_started = false;
std::string g_wolverine_startup_present_effect;
int32_t g_wolverine_startup_fsr_limit = 1080;

__attribute__((constructor)) static void ConfigureSupportedOrientations() {
  // SDL reads this hint during initialization to publish the orientations the
  // application supports to UIKit. UIKit's scene geometry API below performs
  // the actual launcher-to-game rotation.
  SDL_SetHint(SDL_HINT_ORIENTATIONS, "Portrait LandscapeLeft LandscapeRight");
}

bool IsSceneOrientation(UIWindowScene* scene,
                        UIInterfaceOrientationMask requested) {
  if (!scene) return false;
  switch (scene.effectiveGeometry.interfaceOrientation) {
    case UIInterfaceOrientationPortrait:
      return (requested & UIInterfaceOrientationMaskPortrait) != 0;
    case UIInterfaceOrientationLandscapeLeft:
      return (requested & UIInterfaceOrientationMaskLandscapeLeft) != 0;
    case UIInterfaceOrientationLandscapeRight:
      return (requested & UIInterfaceOrientationMaskLandscapeRight) != 0;
    case UIInterfaceOrientationPortraitUpsideDown:
      return (requested & UIInterfaceOrientationMaskPortraitUpsideDown) != 0;
    default:
      return false;
  }
}

void WaitForSceneOrientation(UIWindowScene* scene,
                             UIInterfaceOrientationMask requested,
                             int attempts_left,
                             std::function<void(bool)> completion) {
  if (IsSceneOrientation(scene, requested)) {
    completion(true);
    return;
  }
  if (attempts_left <= 0) {
    completion(false);
    return;
  }
  dispatch_after(
      dispatch_time(DISPATCH_TIME_NOW, 50 * NSEC_PER_MSEC),
      dispatch_get_main_queue(), ^{
        WaitForSceneOrientation(scene, requested, attempts_left - 1,
                                completion);
      });
}

// Change SDL's live orientation mask, then invalidate UIKit's cached mask.
void SetWolverineOrientationMask(UIWindowScene* scene, const char* orientations) {
  const bool ok = SDL_SetHint(SDL_HINT_ORIENTATIONS, orientations);
  if (scene) {
    for (UIWindow* window in scene.windows) {
      for (UIViewController* controller = window.rootViewController; controller;
           controller = controller.presentedViewController) {
        [controller setNeedsUpdateOfSupportedInterfaceOrientations];
      }
    }
  }
  REXLOG_INFO("Wolverine orientation policy: {} SDL_hint_ok={}", orientations, ok);
}

void RequestSceneOrientation(UIInterfaceOrientationMask requested,
                             std::function<void(bool)> completion) {
  dispatch_async(dispatch_get_main_queue(), ^{
    UIWindowScene* window_scene = nil;
    for (UIScene* candidate in UIApplication.sharedApplication.connectedScenes) {
      if (![candidate isKindOfClass:[UIWindowScene class]]) continue;
      UIWindowScene* scene = (UIWindowScene*)candidate;
      const auto state = scene.activationState;
      if (state == UISceneActivationStateForegroundActive ||
          state == UISceneActivationStateForegroundInactive) {
        window_scene = scene;
        break;
      }
    }
    if (!window_scene) {
      if (requested == UIInterfaceOrientationMaskLandscapeLeft)
        SetWolverineOrientationMask(nil, "LandscapeLeft LandscapeRight");
      if (completion) completion(false);
      return;
    }

    auto completed = std::make_shared<std::atomic_bool>(false);
    auto callback =
        std::make_shared<std::function<void(bool)>>(completion);
    auto finish = [completed, callback](bool rotated) {
      if (!completed->exchange(true) && *callback) {
        (*callback)(rotated);
      }
    };

    SetWolverineOrientationMask(window_scene,
        requested == UIInterfaceOrientationMaskPortrait ? "Portrait" : "LandscapeLeft");
    UIWindowSceneGeometryPreferencesIOS* preferences =
        [[UIWindowSceneGeometryPreferencesIOS alloc]
            initWithInterfaceOrientations:requested];
    [window_scene
        requestGeometryUpdateWithPreferences:preferences
                                errorHandler:^(NSError* error) {
                                  REXLOG_WARN(
                                      "Wolverine orientation request rejected: {}",
                                      error.localizedDescription.UTF8String
                                          ? error.localizedDescription.UTF8String
                                          : "unknown error");
                                }];
    WaitForSceneOrientation(window_scene, requested, 50,
        [window_scene, requested, finish](bool rotated) {
          // Force clockwise only for the initial request. The system is
          // free to follow physical rotation (and its rotation lock) later.
          if (requested == UIInterfaceOrientationMaskLandscapeLeft)
            SetWolverineOrientationMask(window_scene, "LandscapeLeft LandscapeRight");
          finish(rotated);
        });
  });
}


std::filesystem::path DocumentsDirectory() {
  @autoreleasepool {
    NSArray<NSURL*>* urls = [[NSFileManager defaultManager]
        URLsForDirectory:NSDocumentDirectory
               inDomains:NSUserDomainMask];
    NSURL* url = urls.firstObject;
    if (url != nil && url.isFileURL && url.path.length > 0) {
      const char* path = url.path.fileSystemRepresentation;
      if (path != nullptr && *path != '\0') {
        return std::filesystem::path(path);
      }
    }

    // LiveContainer and SideStore can virtualize HOME. Foundation resolves the
    // app's actual Documents directory above; this fallback is for ordinary
    // iOS app containers only.
    const char* home = std::getenv("HOME");
    if (home != nullptr && *home != '\0') {
      return std::filesystem::path(home) / "Documents";
    }
  }
  return {};
}

// ReXGlue's iOS entry point needs the same Files-visible Documents path before
// it builds arguments and redirects stderr. HOME can point at an installer or
// container staging directory under SideStore/LiveContainer, so expose the
// Foundation-resolved path through a small C ABI hook.
const char* DocumentsDirectoryCString() {
  static const std::string path = DocumentsDirectory().string();
  return path.c_str();
}

// Automatically fold the on-disk settings and incremental stderr into the
// normal session log. The timer runs on the UI thread, so offsets are serialized.
static dispatch_source_t g_wolverine_report_timer = nullptr;
static std::streamoff g_wolverine_stderr_offset = 0;
static std::filesystem::path diagnostics_directory;
static std::filesystem::path stderr_location;
static std::string g_wolverine_last_config;
static void UpdateWolverineSessionReport(const std::filesystem::path& config_path) {
  @autoreleasepool {
    std::ifstream config(config_path, std::ios::binary);
    if (config) {
      std::array<char, 16384> data{};
      config.read(data.data(), data.size());
      std::string snapshot(data.data(), size_t(config.gcount()));
      if (snapshot != g_wolverine_last_config) {
        g_wolverine_last_config = snapshot;
        REXLOG_INFO("Wolverine configuration snapshot (max 16KiB):\n{}", snapshot);
      }
    }
    std::ifstream stderr_file(stderr_location,
                              std::ios::binary | std::ios::ate);
    if (!stderr_file) return;
    const auto end_pos = stderr_file.tellg();
    if (end_pos < 0) return;
    const auto end = static_cast<std::streamoff>(end_pos);
    if (end < g_wolverine_stderr_offset) g_wolverine_stderr_offset = 0;
    if (end <= g_wolverine_stderr_offset) return;
    // Bound each sample; a runaway stderr stream must not flood the main log.
    const std::streamoff begin = std::max(g_wolverine_stderr_offset, end - 32768);
    stderr_file.seekg(begin);
    std::array<char, 32768> bytes{};
    stderr_file.read(bytes.data(), bytes.size());
    const auto count = stderr_file.gcount();
    if (count > 0) {
      REXLOG_INFO("Wolverine stderr snapshot (offset={}, omitted={}):\n{}",
                  begin, begin - g_wolverine_stderr_offset,
                  std::string(bytes.data(), size_t(count)));
      g_wolverine_stderr_offset = begin + count;
    }
  }
}
static void StartWolverineSessionReport(const std::filesystem::path& config_path) {
  if (g_wolverine_report_timer) return;
  g_wolverine_stderr_offset = 0;
  g_wolverine_last_config.clear();
  UpdateWolverineSessionReport(config_path);
  g_wolverine_report_timer = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, 0,
                                                    dispatch_get_main_queue());
  dispatch_source_set_timer(g_wolverine_report_timer,
      dispatch_time(DISPATCH_TIME_NOW, 5 * NSEC_PER_SEC), 5 * NSEC_PER_SEC, NSEC_PER_SEC);
  dispatch_source_set_event_handler(g_wolverine_report_timer, ^{
    UpdateWolverineSessionReport(config_path);
  });
  dispatch_resume(g_wolverine_report_timer);
}

bool IsValidEntrypoint(const std::filesystem::path& game_root) {
  const auto xex = game_root / "default.xex";
  std::error_code error;
  if (!std::filesystem::is_regular_file(xex, error) || error ||
      std::filesystem::file_size(xex, error) <= 0x200 || error) {
    return false;
  }

  std::array<char, 4> magic{};
  std::ifstream stream(xex, std::ios::binary);
  stream.read(magic.data(), static_cast<std::streamsize>(magic.size()));
  return stream.good() && magic == std::array<char, 4>{'X', 'E', 'X', '2'};
}

bool IsValidEntrypointFile(const std::filesystem::path& xex) {
  std::error_code error;
  if (!std::filesystem::is_regular_file(xex, error) || error ||
      std::filesystem::file_size(xex, error) <= 0x200 || error) {
    return false;
  }

  std::array<char, 4> magic{};
  std::ifstream stream(xex, std::ios::binary);
  stream.read(magic.data(), static_cast<std::streamsize>(magic.size()));
  return stream.good() && magic == std::array<char, 4>{'X', 'E', 'X', '2'};
}

std::optional<std::string> Sha256File(const std::filesystem::path& path) {
  std::ifstream stream(path, std::ios::binary);
  if (!stream) return std::nullopt;

  CC_SHA256_CTX context;
  if (CC_SHA256_Init(&context) != 1) return std::nullopt;
  std::vector<unsigned char> buffer(1024 * 1024);
  while (stream) {
    stream.read(reinterpret_cast<char*>(buffer.data()),
                static_cast<std::streamsize>(buffer.size()));
    const auto count = stream.gcount();
    if (count > 0 &&
        CC_SHA256_Update(&context, buffer.data(),
                         static_cast<CC_LONG>(count)) != 1) {
      return std::nullopt;
    }
  }
  if (stream.bad()) return std::nullopt;

  std::array<unsigned char, CC_SHA256_DIGEST_LENGTH> digest{};
  if (CC_SHA256_Final(digest.data(), &context) != 1) return std::nullopt;
  constexpr char kHex[] = "0123456789abcdef";
  std::string result;
  result.reserve(CC_SHA256_DIGEST_LENGTH * 2);
  for (const auto byte : digest) {
    result.push_back(kHex[byte >> 4]);
    result.push_back(kHex[byte & 0x0F]);
  }
  return result;
}

const std::string& ExpectedXexSha256() {
  static const std::string expected = XOWUE2IOS_EXPECTED_XEX_SHA256;
  return expected;
}

std::string AbbreviatedHash(const std::string& hash) {
  return hash.size() <= 12 ? hash : hash.substr(0, 12);
}

bool HasEntrypointFile(const std::filesystem::path& game_root) {
  std::error_code error;
  return std::filesystem::is_regular_file(game_root / "default.xex", error) &&
         !error;
}

struct PayloadStats {
  std::uintmax_t bytes = 0;
  size_t files = 0;
};

PayloadStats CountPayload(const std::filesystem::path& root,
                          const std::filesystem::path& excluded_subtree = {}) {
  PayloadStats stats;
  std::error_code error;
  std::vector<std::pair<std::filesystem::path, int>> pending{{root, 0}};
  size_t visited = 0;
  constexpr size_t kMaxEntries = 12000;
  constexpr int kMaxDepth = 6;
  const auto excluded = excluded_subtree.empty()
                            ? std::filesystem::path{}
                            : excluded_subtree.lexically_normal();

  while (!pending.empty() && visited < kMaxEntries) {
    auto [directory, depth] = std::move(pending.back());
    pending.pop_back();
    std::filesystem::directory_iterator it(
        directory, std::filesystem::directory_options::skip_permission_denied,
        error);
    if (error) {
      error.clear();
      continue;
    }
    const std::filesystem::directory_iterator end;
    while (it != end && visited < kMaxEntries) {
      const auto entry_path = it->path().lexically_normal();
      ++visited;
      if (!excluded.empty() && entry_path == excluded) {
        it.increment(error);
        if (error) error.clear();
        continue;
      }
      std::error_code entry_error;
      if (it->is_symlink(entry_error) || entry_error) {
        entry_error.clear();
      } else if (it->is_directory(entry_error) && !entry_error) {
        if (depth < kMaxDepth) {
          pending.emplace_back(entry_path, depth + 1);
        }
      } else if (it->is_regular_file(entry_error) && !entry_error) {
        const auto filename = it->path().filename().string();
        if (filename != "default.xex" && filename != "default.xexp" &&
            filename != "XOWUE2iOS.log" && filename != "XOWUE2iOS-Launcher.log" &&
            filename != "XOWUE2iOS-stderr.log" && filename != ".DS_Store") {
          const auto size = it->file_size(entry_error);
          if (!entry_error) {
            ++stats.files;
            stats.bytes = std::min<std::uintmax_t>(
                stats.bytes + size, std::uintmax_t(1) << 40);
          }
        }
      }
      it.increment(error);
      if (error) error.clear();
    }
  }
  return stats;
}

struct GameLocation {
  std::filesystem::path root;
  std::filesystem::path entrypoint;
  PayloadStats payload;
  std::filesystem::path companion_xexp;
};

std::vector<std::filesystem::path> GameRootCandidates(
    const std::filesystem::path& documents) {
  std::vector<std::filesystem::path> candidates;
  const auto add = [&candidates](std::filesystem::path candidate) {
    if (std::find(candidates.begin(), candidates.end(), candidate) ==
        candidates.end()) {
      candidates.push_back(std::move(candidate));
    }
  };

  // Normal installed app and the path displayed by Files.
  add(documents / "game");
  add(documents / "XOWUE2iOS" / "game");
  add(documents);

  // LiveContainer runs the app inside Documents/Data/Application/<UUID>.
  // The Files app exposes the host Documents directory, so walk a few parents
  // and check each corresponding game/ folder as well.
  auto ancestor = documents;
  for (int depth = 0; depth < 8 && !ancestor.empty(); ++depth) {
    add(ancestor / "game");
    add(ancestor / "XOWUE2iOS" / "game");
    if (ancestor.filename() == "Documents") {
      add(ancestor);
    }
    const auto parent = ancestor.parent_path();
    if (parent == ancestor) {
      break;
    }
    ancestor = parent;
  }

  // Also inspect sibling LiveContainer app documents. The guest's Files-visible
  // copy may have been placed in another private container before this app was
  // launched. This check is limited to the nested Data/Application layout and
  // quietly skips directories that iOS does not let the process read.
  const auto app_containers = documents.parent_path().parent_path();
  const auto data_directory = app_containers.parent_path();
  const auto host_documents = data_directory.parent_path();
  if (app_containers.filename() == "Application" &&
      data_directory.filename() == "Data" &&
      host_documents.filename() == "Documents") {
    std::error_code error;
    std::filesystem::directory_iterator it(app_containers, error);
    const std::filesystem::directory_iterator end;
    while (!error && it != end) {
      std::error_code entry_error;
      if (it->is_directory(entry_error) && !entry_error) {
        const auto guest_documents = it->path() / "Documents";
        add(guest_documents / "game");
        add(guest_documents / "XOWUE2iOS" / "game");
        add(guest_documents);
      }
      it.increment(error);
    }
  }

  return candidates;
}

GameLocation ResolveGameLocation(const std::filesystem::path& documents) {
  const auto candidates = GameRootCandidates(documents);
  GameLocation best;
  bool found_valid_entrypoint = false;
  bool best_has_xexp = false;
  const auto consider = [&](GameLocation location, bool has_xexp) {
    const bool better_payload =
        location.payload.bytes > best.payload.bytes ||
        (location.payload.bytes == best.payload.bytes &&
         location.payload.files > best.payload.files);
    if (!found_valid_entrypoint || better_payload ||
        (location.payload.bytes == best.payload.bytes &&
         location.payload.files == best.payload.files && has_xexp &&
         !best_has_xexp)) {
      best = std::move(location);
      best_has_xexp = has_xexp;
    }
    found_valid_entrypoint = true;
  };

  // Prefer the complete data directory over the first XEX found. In Files and
  // LiveContainer it is common for the user to copy a `game/` folder into the
  // recommended `game/` directory, leaving the XEX one level below its media,
  // update file, or content packages.
  for (const auto& candidate : candidates) {
    if (IsValidEntrypoint(candidate)) {
      const auto xexp = candidate / "default.xexp";
      std::error_code error;
      const bool has_xexp =
          std::filesystem::is_regular_file(xexp, error) && !error;
      consider({candidate, candidate / "default.xex", CountPayload(candidate),
                has_xexp ? xexp : std::filesystem::path{}},
               has_xexp);
    }
  }

  // If the dump was extracted one folder deeper than expected, accept the
  // immediate child that actually contains default.xex and use that as root.
  size_t directories_checked = 0;
  for (const auto& candidate : candidates) {
    if (candidate.filename() != "game") {
      continue;
    }
    std::error_code error;
    std::filesystem::directory_iterator it(candidate, error);
    const std::filesystem::directory_iterator end;
    while (!error && it != end && directories_checked < 256) {
      std::error_code entry_error;
      if (it->is_directory(entry_error) && !entry_error) {
        ++directories_checked;
        if (IsValidEntrypoint(it->path())) {
          const auto nested_root = it->path();
          const auto parent = candidate.lexically_normal();
          const auto nested_payload = CountPayload(nested_root);
          const auto nested_xexp = nested_root / "default.xexp";
          std::error_code nested_xexp_error;
          const bool has_nested_xexp =
              std::filesystem::is_regular_file(nested_xexp,
                                               nested_xexp_error) &&
              !nested_xexp_error;
          const auto parent_xexp = parent / "default.xexp";
          std::error_code parent_xexp_error;
          const bool has_parent_xexp =
              std::filesystem::is_regular_file(parent_xexp,
                                               parent_xexp_error) &&
              !parent_xexp_error;
          const auto nested_companion =
              has_nested_xexp ? nested_xexp
                              : has_parent_xexp ? parent_xexp
                                                : std::filesystem::path{};
          consider({nested_root, nested_root / "default.xex", nested_payload,
                    nested_companion},
                   has_nested_xexp || has_parent_xexp);
          if (parent.filename() == "game") {
            const auto parent_payload = CountPayload(parent, nested_root);
            // Mount the parent if its own extracted payload is richer, or if
            // the XEX update companion is beside the nested executable.
            if (parent_payload.files > 0 || has_parent_xexp) {
              consider({parent, nested_root / "default.xex", parent_payload,
                        has_parent_xexp ? parent_xexp : std::filesystem::path{}},
                       has_parent_xexp);
            }
          }
        }
      }
      it.increment(error);
    }
    if (directories_checked >= 256) {
      break;
    }
  }

  if (found_valid_entrypoint) {
    return best;
  }

  // If a file exists but is malformed, keep its directory visible so the UI
  // can report that state instead of silently saying no files were found.
  for (const auto& candidate : candidates) {
    if (HasEntrypointFile(candidate)) {
      return {candidate, candidate / "default.xex", CountPayload(candidate), {}};
    }
  }
  const auto fallback = documents / "game";
  return {fallback, fallback / "default.xex", CountPayload(fallback), {}};
}

void PrepareCompanionXexp(const GameLocation& location) {
  if (location.companion_xexp.empty() ||
      location.companion_xexp == location.root / "default.xexp") {
    return;
  }
  const auto target = location.root / "default.xexp";
  std::error_code error;
  const auto target_status = std::filesystem::symlink_status(target, error);
  if ((!error && std::filesystem::exists(target_status)) ||
      (error && error != std::errc::no_such_file_or_directory)) {
    return;
  }
  error.clear();
  if (!std::filesystem::is_regular_file(location.companion_xexp, error) || error) {
    return;
  }
  error.clear();
  const auto relative_source =
      std::filesystem::relative(location.companion_xexp, location.root, error);
  if (!error && !relative_source.empty()) {
    std::filesystem::create_symlink(relative_source, target, error);
  }
  if (error) {
    error.clear();
    std::filesystem::copy_file(location.companion_xexp, target,
                               std::filesystem::copy_options::none, error);
  }
}

bool PrepareEntrypointAtRoot(const GameLocation& location,
                             std::string* error_message) {
  const auto target = location.root / "default.xex";
  if (IsValidEntrypoint(target.parent_path())) {
    PrepareCompanionXexp(location);
    return true;
  }
  if (!IsValidEntrypointFile(location.entrypoint)) {
    if (error_message) *error_message = "default.xex não está mais disponível.";
    return false;
  }

  std::error_code error;
  const auto status = std::filesystem::symlink_status(target, error);
  if (!error && std::filesystem::exists(status)) {
    if (IsValidEntrypointFile(target)) {
      PrepareCompanionXexp(location);
      return true;
    }
    if (error_message) {
      *error_message = "Já existe um default.xex inválido na pasta de dados.";
    }
    return false;
  }

  error.clear();
  const auto relative_source =
      std::filesystem::relative(location.entrypoint, location.root, error);
  if (!error && !relative_source.empty()) {
    std::filesystem::create_symlink(relative_source, target, error);
    if (!error && IsValidEntrypointFile(target)) {
      PrepareCompanionXexp(location);
      return true;
    }
    std::error_code remove_error;
    std::filesystem::remove(target, remove_error);
  }

  error.clear();
  std::filesystem::copy_file(location.entrypoint, target,
                             std::filesystem::copy_options::none, error);
  if (!error && IsValidEntrypointFile(target)) {
    PrepareCompanionXexp(location);
    return true;
  }
  if (error_message) {
    *error_message = "Não consegui preparar default.xex na raiz dos dados. "
                     "Verifique se a pasta está gravável.";
  }
  return false;
}

ImU32 HudColor(float r, float g, float b, float a) {
  return ImGui::ColorConvertFloat4ToU32(ImVec4(r, g, b, a));
}

void DrawClawMark(ImDrawList* draw, const ImVec2& origin, float size,
                  ImU32 color, float thickness) {
  for (int i = 0; i < 3; ++i) {
    const float x = origin.x + float(i) * size * 0.24f;
    const ImVec2 a(x + size * 0.08f, origin.y);
    const ImVec2 b(x + size * 0.43f, origin.y + size * 0.78f);
    draw->AddLine(a, b, HudColor(0.0f, 0.0f, 0.0f, 0.55f), thickness + 5.0f);
    draw->AddLine(a, b, color, thickness);
  }
}

void DrawLabel(ImDrawList* draw, ImFont* font, float size, const ImVec2& pos,
               ImU32 color, const char* text) {
  if (text && *text) {
    draw->AddText(font, size, pos, color, text);
  }
}

// ImGuiDrawer lays this app out in physical framebuffer pixels. A 402-point
// iPhone reference therefore occupies about 1206 UI pixels on a 3x display.
// Keep the UI in point-sized proportions instead of capping that conversion at
// 1.3x, which made the launcher and tap targets about one third their intended
// size on current iPhones.
float WolverineUiScale(ImVec2 screen) {
  const float shorter = std::min(screen.x, screen.y);
  return std::clamp(shorter / 402.0f, 0.82f, 4.2f);
}

std::string HumanSize(std::uintmax_t bytes) {
  constexpr double kKiB = 1024.0;
  constexpr double kMiB = kKiB * 1024.0;
  constexpr double kGiB = kMiB * 1024.0;
  char buffer[64]{};
  if (bytes >= static_cast<std::uintmax_t>(kGiB)) {
    std::snprintf(buffer, sizeof(buffer), "%.1f GB", double(bytes) / kGiB);
  } else if (bytes >= static_cast<std::uintmax_t>(kMiB)) {
    std::snprintf(buffer, sizeof(buffer), "%.0f MB", double(bytes) / kMiB);
  } else if (bytes >= static_cast<std::uintmax_t>(kKiB)) {
    std::snprintf(buffer, sizeof(buffer), "%.0f KB", double(bytes) / kKiB);
  } else {
    std::snprintf(buffer, sizeof(buffer), "%llu bytes",
                  static_cast<unsigned long long>(bytes));
  }
  return buffer;
}

struct WolverineViewport {
  float x0 = 0.0f;
  float y0 = 0.0f;
  float x1 = 1.0f;
  float y1 = 1.0f;
};

WolverineViewport GameViewport(ImVec2 size) {
  constexpr float kGameAspect = 16.0f / 9.0f;
  if (size.x <= 0.0f || size.y <= 0.0f) return {};
  const float aspect = size.x / size.y;
  if (aspect > kGameAspect) {
    const float width_fraction = kGameAspect / aspect;
    const float side = (1.0f - width_fraction) * 0.5f;
    return {side, 0.0f, 1.0f - side, 1.0f};
  }
  const float height_fraction = aspect / kGameAspect;
  const float top = (1.0f - height_fraction) * 0.5f;
  return {0.0f, top, 1.0f, 1.0f - top};
}

void FitTouchLayoutToGameViewport(ImVec2 screen) {
  if (screen.x <= 0.0f || screen.y <= 0.0f) return;
  const WolverineViewport viewport = GameViewport(screen);
  const float viewport_width = (viewport.x1 - viewport.x0) * screen.x;
  const float viewport_height = (viewport.y1 - viewport.y0) * screen.y;
  const float radius_scale =
      std::min(viewport_width, viewport_height) / std::min(screen.x, screen.y);

  size_t count = 0;
  const auto* controls = rex::input::touch::TouchLayout(&count);
  if (!controls || count == 0) return;
  const std::vector<rex::input::touch::TouchControl> original(controls,
                                                               controls + count);
  // HUD v5: floating sticks plus larger and compact four-way controls.
  for (const auto& c : original) {
    using Id = rex::input::touch::TouchControlId;
    float x=c.centre_x, y=c.centre_y, r=c.radius;
    switch(c.id) {
      case Id::kLeftStick: x=.120f; y=.760f; r=.145f; break;
      case Id::kRightStick: x=.880f; y=.760f; r=.145f; break;
      case Id::kY: x=.883f; y=.243f; r=.059f; break;
      case Id::kB: x=.944f; y=.356f; r=.059f; break;
      case Id::kA: x=.883f; y=.471f; r=.059f; break;
      case Id::kX: x=.822f; y=.356f; r=.059f; break;
      case Id::kLeftShoulder: x=.052f; y=.082f; r=.042f; break;
      case Id::kLeftTrigger: x=.169f; y=.082f; r=.042f; break;
      case Id::kRightShoulder: x=.947f; y=.082f; r=.042f; break;
      case Id::kRightTrigger: x=.829f; y=.082f; r=.042f; break;
      case Id::kBack: x=.414f; y=.082f; r=.040f; break;
      case Id::kMenu: x=.501f; y=.082f; r=.040f; break;
      case Id::kStart: x=.586f; y=.082f; r=.049f; break;
      case Id::kDPadUp: x=.304f; y=.630f; r=.058f; break;
      case Id::kDPadDown: x=.304f; y=.806f; r=.058f; break;
      case Id::kDPadLeft: x=.268f; y=.718f; r=.058f; break;
      case Id::kDPadRight: x=.340f; y=.718f; r=.058f; break;
      default: break;
    }
    rex::input::touch::SetTouchControlPlacement(c.id,x,y,r*radius_scale);
  }
  rex::input::touch::SaveTouchLayout();
}

class WolverineTouchHudDialog final : public rex::ui::ImGuiDialog {
 public:
  WolverineTouchHudDialog(rex::ui::ImGuiDrawer* drawer,
                          bool fit_default_layout,
                          std::function<bool()> settings_visible)
      : ImGuiDialog(drawer),
        fit_default_layout_(fit_default_layout),
        settings_visible_(std::move(settings_visible)) {}

  bool WantsContinuousRepaint() const override { return true; }

 protected:
  void OnDraw(ImGuiIO& io) override {
    if (io.DisplaySize.x <= 0.0f || io.DisplaySize.y <= 0.0f ||
        (settings_visible_ && settings_visible_()) ||
        !REXCVAR_GET(touch_controls)) {
      return;
    }
    if (fit_default_layout_ && io.DisplaySize.x > io.DisplaySize.y) {
      FitTouchLayoutToGameViewport(io.DisplaySize);
      fit_default_layout_ = false;
    }
    size_t count = 0;
    const auto* controls = rex::input::touch::TouchLayout(&count);
    if (!controls || count == 0) return;
    const float shorter = std::min(io.DisplaySize.x, io.DisplaySize.y);
    const float ui_scale = WolverineUiScale(io.DisplaySize);
    const float opacity = std::clamp(float(REXCVAR_GET(touch_opacity)), 0.0f, 1.5f);
    if (opacity <= 0.0f) return;
    const auto state = rex::input::touch::GetTouchVisualState();
    // Inactive touch input means the physical gamepad owns guest input.
    // Keep the gear visible and clickable through the SDK finger event watch.
    const bool gear_only = !state.active && !state.editing;

    ImGui::SetNextWindowPos(ImVec2(0.0f, 0.0f), ImGuiCond_Always);
    ImGui::SetNextWindowSize(io.DisplaySize, ImGuiCond_Always);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.0f, 0.0f, 0.0f, 0.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0.0f, 0.0f));
    ImGui::Begin("##wolverine_touch_hud", nullptr,
                 ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                     ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoBackground |
                     ImGuiWindowFlags_NoBringToFrontOnFocus |
                      (state.editing ? ImGuiWindowFlags_None
                                     : ImGuiWindowFlags_NoInputs));

    // Draw at the same size and position used by the touch hit tests.
    const float line = std::max(1.8f, shorter * 0.0032f);
    const ImU32 ivory = HudColor(0.98f, 0.98f, 0.95f,
                                  std::clamp(0.96f * opacity, 0.0f, 1.0f));
    const ImU32 steel = HudColor(0.76f, 0.80f, 0.81f,
                                  std::clamp(0.94f * opacity, 0.0f, 1.0f));
    const ImU32 gold = HudColor(1.00f, 0.68f, 0.32f,
                                 std::clamp(0.98f * opacity, 0.0f, 1.0f));
    const ImU32 idle = HudColor(0.035f, 0.044f, 0.050f,
                                 std::clamp(0.64f * opacity, 0.0f, 0.82f));
    const ImU32 pressed_fill = HudColor(0.62f, 0.17f, 0.08f,
                                         std::clamp(0.78f * opacity, 0.0f, 0.94f));

    ImDrawList* draw = ImGui::GetForegroundDrawList();
    for (size_t i = 0; i < count; ++i) {
      const auto& control = controls[i];
      if (gear_only && control.id != rex::input::touch::TouchControlId::kMenu) continue;
      const float radius = control.radius * shorter;
      const ImVec2 center(control.centre_x * io.DisplaySize.x,
                          control.centre_y * io.DisplaySize.y);
      const size_t id = size_t(control.id);
      const bool pressed = state.active && id < state.pressed.size() &&
                           state.pressed[id];
      const bool selected = state.editing && state.held == control.id;
      const ImU32 outline = (pressed || selected) ? ivory : steel;
      const ImU32 icon = (pressed || selected) ? gold : ivory;
      const ImU32 fill = pressed ? pressed_fill : idle;
      const char* label = control.label ? control.label : "";

      if (control.is_stick) {
        draw->AddCircleFilled(center, radius, fill, 48);
        draw->AddCircle(center, radius, HudColor(0.0f, 0.0f, 0.0f, 0.58f),
                        48, line * 2.8f);
        draw->AddCircle(center, radius, outline, 48, line * 1.20f);
        draw->AddCircle(center, radius * 0.66f,
                        HudColor(0.72f, 0.76f, 0.78f,
                                 std::clamp(0.27f * opacity, 0.0f, 0.40f)),
                        40, line * 0.85f);
        const float x = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_x : state.right_x;
        const float y = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_y : state.right_y;
        const ImVec2 thumb(center.x + x * radius * 0.61f,
                           center.y - y * radius * 0.61f);
        const float thumb_radius = radius * 0.27f;
        draw->AddCircleFilled(thumb, thumb_radius,
                              HudColor(0.10f, 0.12f, 0.13f,
                                       std::clamp(0.75f * opacity, 0.0f, 0.92f)),
                              36);
        draw->AddCircle(thumb, thumb_radius, icon, 36, line);
        draw->AddCircleFilled(thumb, std::max(1.5f, thumb_radius * 0.07f),
                              icon, 16);
        continue;
      }

      const bool shoulder =
          control.id == rex::input::touch::TouchControlId::kLeftShoulder ||
          control.id == rex::input::touch::TouchControlId::kRightShoulder ||
          control.id == rex::input::touch::TouchControlId::kLeftTrigger ||
          control.id == rex::input::touch::TouchControlId::kRightTrigger;
      if (shoulder) {
        const ImVec2 half(radius * 1.43f, radius * 0.67f);
        const ImVec2 lo(center.x - half.x, center.y - half.y);
        const ImVec2 hi(center.x + half.x, center.y + half.y);
        draw->AddRectFilled(lo, hi, fill, half.y);
        draw->AddRect(lo, hi, HudColor(0.0f, 0.0f, 0.0f, 0.58f),
                      half.y, 0, line * 2.8f);
        draw->AddRect(lo, hi, outline, half.y, 0, line * 1.15f);
        const float font_size = std::clamp(radius * 0.63f,
                                           10.0f * ui_scale, 16.0f * ui_scale);
        const ImVec2 text_size = imgui_drawer()->ui_font_semibold()->CalcTextSizeA(
            font_size, FLT_MAX, 0.0f, label);
        draw->AddText(imgui_drawer()->ui_font_semibold(), font_size,
                      ImVec2(center.x - text_size.x * 0.5f,
                             center.y - text_size.y * 0.5f),
                      ivory, label);
        continue;
      }

      const bool direction =
          control.glyph == rex::input::touch::TouchGlyph::kUp ||
          control.glyph == rex::input::touch::TouchGlyph::kDown ||
          control.glyph == rex::input::touch::TouchGlyph::kLeft ||
          control.glyph == rex::input::touch::TouchGlyph::kRight;
      if (direction) {
        const float half = radius * 0.73f;
        const ImVec2 lo(center.x - half, center.y - half);
        const ImVec2 hi(center.x + half, center.y + half);
        draw->AddRectFilled(lo, hi, fill, half * 0.23f);
        draw->AddRect(lo, hi, HudColor(0.0f, 0.0f, 0.0f, 0.58f),
                      half * 0.23f, 0, line * 2.8f);
        draw->AddRect(lo, hi, outline, half * 0.23f, 0, line * 1.15f);
        const float tip = radius * 0.37f;
        ImVec2 a(center.x, center.y - tip);
        ImVec2 b(center.x - tip, center.y + tip);
        ImVec2 c(center.x + tip, center.y + tip);
        if (control.glyph == rex::input::touch::TouchGlyph::kDown) {
          a.y = center.y + tip; b.y = center.y - tip; c.y = center.y - tip;
        } else if (control.glyph == rex::input::touch::TouchGlyph::kLeft) {
          a = ImVec2(center.x - tip, center.y);
          b = ImVec2(center.x + tip, center.y - tip);
          c = ImVec2(center.x + tip, center.y + tip);
        } else if (control.glyph == rex::input::touch::TouchGlyph::kRight) {
          a = ImVec2(center.x + tip, center.y);
          b = ImVec2(center.x - tip, center.y - tip);
          c = ImVec2(center.x - tip, center.y + tip);
        }
        draw->AddTriangleFilled(a, b, c, ivory);
        continue;
      }

      const float button_radius = radius * 0.91f;
      draw->AddCircleFilled(center, button_radius, fill, 40);
      draw->AddCircle(center, button_radius,
                      HudColor(0.0f, 0.0f, 0.0f, 0.58f), 40, line * 2.8f);
      draw->AddCircle(center, button_radius, outline, 40, line * 1.15f);
      if (control.glyph == rex::input::touch::TouchGlyph::kBack) {
        draw->AddLine(ImVec2(center.x + radius * 0.19f, center.y - radius * 0.27f),
                      ImVec2(center.x - radius * 0.18f, center.y), ivory, line * 1.5f);
        draw->AddLine(ImVec2(center.x - radius * 0.18f, center.y),
                      ImVec2(center.x + radius * 0.19f, center.y + radius * 0.27f),
                      ivory, line * 1.5f);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kStart) {
        // The game's title screen asks for START, not a generic hamburger.
        const char* text = "START";
        const float font = 10.0f * ui_scale;
        const ImVec2 size = imgui_drawer()->ui_font_bold()->CalcTextSizeA(
            font, FLT_MAX, 0.0f, text);
        draw->AddText(imgui_drawer()->ui_font_bold(), font,
                      ImVec2(center.x - size.x * 0.5f,
                             center.y - size.y * 0.5f), ivory, text);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kMenu) {
        draw->AddCircle(center, radius * 0.23f, gold, 24, line * 1.2f);
        for (int tooth = 0; tooth < 8; ++tooth) {
          const float angle = float(tooth) * 0.78539816339f;
          draw->AddLine(
              ImVec2(center.x + std::cos(angle) * radius * 0.31f,
                     center.y + std::sin(angle) * radius * 0.31f),
              ImVec2(center.x + std::cos(angle) * radius * 0.42f,
                     center.y + std::sin(angle) * radius * 0.42f),
              gold, line * 1.1f);
        }
      } else if (*label) {
        const float font_size = std::clamp(radius * 0.80f,
                                           13.0f * ui_scale,
                                           26.0f * ui_scale);
        const ImVec2 text_size = imgui_drawer()->ui_font_bold()->CalcTextSizeA(
            font_size, FLT_MAX, 0.0f, label);
        draw->AddText(imgui_drawer()->ui_font_bold(), font_size,
                      ImVec2(center.x - text_size.x * 0.5f,
                             center.y - text_size.y * 0.5f),
                      ivory, label);
      }
    }

    if (state.editing) {
      const WolverineViewport viewport = GameViewport(io.DisplaySize);
      const float viewport_width = (viewport.x1 - viewport.x0) * io.DisplaySize.x;
      const float panel_w = std::min(viewport_width * 0.56f,
                                     std::max(250.0f * ui_scale, shorter * 0.82f));
      const float panel_h = std::clamp(shorter * 0.105f,
                                       48.0f * ui_scale,
                                       76.0f * ui_scale);
      const float panel_x = (io.DisplaySize.x - panel_w) * 0.5f;
      const float panel_y = shorter * 0.16f;
      const float gap = std::max(6.0f * ui_scale, panel_h * 0.08f);
      const float button_w = (panel_w - gap * 4.0f) / 3.0f;
      const ImVec2 panel_min(panel_x, panel_y);
      const ImVec2 panel_max(panel_x + panel_w, panel_y + panel_h);
      draw->AddRectFilled(panel_min, panel_max,
                          HudColor(0.035f, 0.043f, 0.048f, 0.94f), panel_h * 0.22f);
      draw->AddRect(panel_min, panel_max, gold, panel_h * 0.22f, 0, line * 1.25f);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(),
                std::clamp(panel_h * 0.20f, 10.0f * ui_scale,
                           14.0f * ui_scale),
                ImVec2(panel_min.x + gap, panel_min.y + panel_h * 0.10f),
                steel, "AJUSTAR HUD TÁTIL");

      const float action_y = panel_min.y + panel_h * 0.43f;
      const float action_h = panel_h * 0.45f;
      const char* action_labels[3] = {"−", "CONCLUÍDO", "+"};
      for (int action = 0; action < 3; ++action) {
        const float x = panel_min.x + gap + float(action) * (button_w + gap);
        const ImVec2 lo(x, action_y);
        const ImVec2 hi(x + button_w, action_y + action_h);
        ImGui::SetCursorScreenPos(lo);
        ImGui::InvisibleButton(action == 0 ? "##hud_smaller"
                                : action == 1 ? "##hud_done" : "##hud_bigger",
                               ImVec2(button_w, action_h));
        const bool hovered = ImGui::IsItemHovered();
        const bool active = ImGui::IsItemActive();
        const bool clicked = ImGui::IsItemClicked();
        draw->AddRectFilled(lo, hi,
                            active ? HudColor(0.44f, 0.18f, 0.10f, 0.96f)
                                   : hovered ? HudColor(0.20f, 0.11f, 0.08f, 0.96f)
                                             : HudColor(0.075f, 0.085f, 0.090f, 0.96f),
                            action_h * 0.24f);
        draw->AddRect(lo, hi, action == 1 ? gold : steel,
                      action_h * 0.24f, 0, line);
        const float font = action == 1
                               ? std::clamp(action_h * 0.40f,
                                            11.0f * ui_scale,
                                            16.0f * ui_scale)
                               : std::clamp(action_h * 0.58f,
                                            14.0f * ui_scale,
                                            22.0f * ui_scale);
        const ImVec2 text = imgui_drawer()->ui_font_semibold()->CalcTextSizeA(
            font, FLT_MAX, button_w - 4.0f, action_labels[action]);
        draw->AddText(imgui_drawer()->ui_font_semibold(), font,
                      ImVec2(x + (button_w - text.x) * 0.5f,
                             action_y + (action_h - text.y) * 0.5f),
                      ivory, action_labels[action]);
        if (clicked) {
          if (action == 0) {
            rex::input::touch::NudgeTouchControlSize(0.90f);
          } else if (action == 1) {
            rex::input::touch::SetTouchLayoutEditing(false);
            rex::input::touch::SaveTouchLayout();
            rex::input::touch::SetTouchLayoutReservedRect(0.0f, 0.0f, 0.0f, 0.0f);
          } else {
            rex::input::touch::NudgeTouchControlSize(1.10f);
          }
        }
      }
      rex::input::touch::SetTouchLayoutReservedRect(
          panel_min.x / io.DisplaySize.x, panel_min.y / io.DisplaySize.y,
          panel_max.x / io.DisplaySize.x, panel_max.y / io.DisplaySize.y);
    }
    ImGui::End();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor();
  }

 private:
  bool fit_default_layout_ = false;
  std::function<bool()> settings_visible_;
};

class WolverineLauncherDialog final : public rex::ui::ImGuiDialog {
 public:
  WolverineLauncherDialog(rex::ui::ImGuiDrawer* drawer,
                          rex::PathConfig paths,
                          std::function<void(rex::PathConfig)> resume,
                          std::function<void()> open_settings,
                          std::function<bool()> settings_open)
      : ImGuiDialog(drawer),
        paths_(std::move(paths)),
        resume_(std::move(resume)),
        open_settings_(std::move(open_settings)),
        settings_open_(std::move(settings_open)),
        game_root_(paths_.game_data_root) {}

  bool WantsContinuousRepaint() const override { return true; }

 protected:
  void LoadCover() {
    if (cover_ || attempted_) return;
    auto* renderer = imgui_drawer()->WolverineDrawer();
    if (!renderer) return;
    attempted_ = true;
    @autoreleasepool {
      NSString* path = [[NSBundle mainBundle] pathForResource:@"Logan" ofType:@"jpg"];
      if (!path) return;
      UIImage* picture = [UIImage imageWithContentsOfFile:path];
      CGImageRef image = picture.CGImage;
      if (!image) return;
      const size_t w = CGImageGetWidth(image), h = CGImageGetHeight(image);
      if (!w || !h || w > 4096 || h > 4096) return;
      std::vector<uint8_t> pixels(w * h * 4);
      auto rgb = CGColorSpaceCreateDeviceRGB();
      CGContextRef bitmap = CGBitmapContextCreate(pixels.data(), w, h, 8,
          4*w, rgb, uint32_t(kCGImageAlphaPremultipliedLast) | uint32_t(kCGBitmapByteOrder32Big));
      CGColorSpaceRelease(rgb);
      if (!bitmap) return;
      CGContextDrawImage(bitmap, CGRectMake(0,0,w,h), image);
      CGContextRelease(bitmap);
      cover_ = renderer->CreateTexture(uint32_t(w), uint32_t(h),
          rex::ui::ImmediateTextureFilter::kLinear, false, pixels.data());
      REXLOG_INFO("Logan launcher: cover={} {}x{}", bool(cover_), w, h);
    }
  }

  void OnDraw(ImGuiIO& io) override {
    if (starting_) {
      starting_ = false;
      StartGame();
      return;
    }
    if (settings_open_ && settings_open_()) return;
    RefreshWhenDue();
    const ImVec2 screen = io.DisplaySize;
    const float w = screen.x, h = screen.y;
    if (w < 1 || h < 1) return;
    LoadCover();
    const bool wide = w > h * 1.15f;
    const float u = std::min(WolverineUiScale(screen), h/(wide ? 385.f : 740.f));
    const float cx = wide ? w*.715f : w*.5f;
    const float span = std::min((wide ? w*.40f : w*.88f), 390*u);
    const float x = cx - span*.5f;
    const float title = wide ? h*.10f : std::min(h*.533f, h-361*u);
    const float playY = wide ? h*.475f : h-242*u;
    const bool ready = entrypoint_valid_ && entrypoint_matches_build_ && payload_ready_;
    constexpr ImU32 ink = IM_COL32(7,14,22,255), mist = IM_COL32(173,191,207,255);
    constexpr ImU32 white = IM_COL32(245,248,250,255), gold = IM_COL32(255,193,97,255);
    constexpr ImU32 clear = IM_COL32(7,14,22,0);
    ImGui::SetNextWindowPos(ImVec2(0,0), ImGuiCond_Always);
    ImGui::SetNextWindowSize(screen, ImGuiCond_Always);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0,0));
    ImGui::Begin("##logan_home", nullptr, ImGuiWindowFlags_NoDecoration |
        ImGuiWindowFlags_NoMove | ImGuiWindowFlags_NoSavedSettings |
        ImGuiWindowFlags_NoBackground | ImGuiWindowFlags_NoScrollWithMouse);
    auto* d = ImGui::GetWindowDrawList();
    auto* regular = imgui_drawer()->ui_font();
    auto* medium = imgui_drawer()->ui_font_semibold();
    auto* bold = imgui_drawer()->ui_font_bold();
    if (!regular) regular = ImGui::GetFont();
    if (!medium) medium = regular;
    if (!bold) bold = medium;
    d->AddRectFilled({0,0}, screen, ink);
    const float artH = wide ? h : title + 63*u;
    const float artW = wide ? w*.525f : w;
    if (cover_) {
      const float aspect = (float(cover_->width)*artH)/(float(cover_->height)*artW);
      const float du = .5f*std::min(1.f,1.f/aspect), dv = .5f*std::min(1.f,aspect);
      d->AddImage(reinterpret_cast<ImTextureID>(cover_.get()), {0,0}, {artW,artH},
                  {.5f-du,.5f-dv}, {.5f+du,.5f+dv});
    } else {
      d->AddRectFilledMultiColor({0,0},{artW,artH},IM_COL32(132,85,40,255),
          IM_COL32(31,51,78,255),ink,ink);
    }
    if (wide) {
      d->AddRectFilledMultiColor({artW*.64f,0},{artW,h},clear,ink,ink,clear);
    } else {
      d->AddRectFilledMultiColor({0,artH*.676f},{w,artH},clear,clear,ink,ink);
    }
    auto centered = [&](ImFont* f, float pt, float mx, float my, float limit,
                        ImU32 color, const char* s) {
      float size = pt*u;
      const float width = f->CalcTextSizeA(size,FLT_MAX,0,s).x;
      size *= std::min(1.f,limit/std::max(width,1.f));
      const auto box = f->CalcTextSizeA(size,FLT_MAX,0,s);
      d->AddText(f,size,{mx-box.x*.5f,my-box.y*.5f},color,s);
    };
    auto rule = [&](float a, float b) {
      d->AddLine({a,title},{b,title},IM_COL32(225,173,97,193),.78f*u);
    };
    rule(x+span*.04f,cx-span*.249f);
    rule(cx+span*.249f,x+span*.96f);
    centered(bold,13,cx,title,span*.455f,gold,"X - M E N   O R I G I N S");
    // Set the wordmark by its actual ink bounds, independent of system font.
    const int first = d->VtxBuffer.Size;
    DrawLabel(d,bold,std::min(44*u,span*.132f),{x,title+6*u},white,"WOLVERINE");
    ImVec2 lo(FLT_MAX,FLT_MAX), hi(-FLT_MAX,-FLT_MAX);
    for (int i=first; i<d->VtxBuffer.Size; ++i) {
      const auto v = d->VtxBuffer[i].pos;
      lo.x=std::min(lo.x,v.x); lo.y=std::min(lo.y,v.y);
      hi.x=std::max(hi.x,v.x); hi.y=std::max(hi.y,v.y);
    }
    const float titleH=std::min(span*.163f,55*u);
    for (int i=first; i<d->VtxBuffer.Size; ++i) {
      auto& v = d->VtxBuffer[i];
      const float t = (v.pos.y-lo.y)/std::max(1.f,hi.y-lo.y);
      v.pos = {x+span*(v.pos.x-lo.x)/std::max(1.f,hi.x-lo.x),title+17*u+titleH*t};
      v.col = IM_COL32(255-int(57*t),255-int(44*t),255-int(32*t),255);
    }
    const float statusY = (title+17*u+titleH+playY)*.5f;
    const char* status = ready ? "Pronto para jogar" :
        !entrypoint_present_ ? "Adicione default.xex à pasta game" :
        !entrypoint_matches_build_ ? "Versão do jogo incompatível" : "Dados incompletos na pasta game";
    if (!launch_error_.empty()) status = launch_error_.c_str();
    if (files_) status = RelativePathText();
    if (ready && !files_ && launch_error_.empty()) {
      const float sw = medium->CalcTextSizeA(14*u,FLT_MAX,0,status).x;
      d->AddCircleFilled({cx-sw*.5f-7*u,statusY},3.6f*u,IM_COL32(100,215,169,255),24);
      centered(medium,14,cx+7*u,statusY,span-25*u,mist,status);
    } else {
      centered(medium,13,cx,statusY,span,ready ? mist : gold,status);
    }
    auto button = [&](const char* id,float left,float top,float width,float height,
                      const char* label,int icon,bool primary,bool enabled) {
      ImGui::SetCursorScreenPos({left,top});
      const bool click=ImGui::InvisibleButton(id,{width,height});
      const bool down=ImGui::IsItemActive();
      const ImVec2 a(left,top), b(left+width,top+height);
      const ImU32 fill = primary && enabled ? (down ? IM_COL32(222,156,66,255) : gold)
          : down ? IM_COL32(38,53,68,255) : IM_COL32(18,30,43,255);
      const ImU32 color = enabled ? (primary ? ink : white) : mist;
      d->AddRectFilled(a,b,fill,15*u);
      if (!primary) d->AddRect(a,b,IM_COL32(51,69,84,255),15*u,0,.85f*u);
      const float my=top+.5f*height, mx=left+.5f*width;
      const float pt = primary ? 19 : 15;
      auto* font = primary ? bold : medium;
      const float textW = std::min(width-44*u,font->CalcTextSizeA(pt*u,FLT_MAX,0,label).x);
      const float ix = mx - textW*.5f - 9*u;
      if (icon==0) {
        d->AddTriangleFilled({ix-5*u,my-8*u},{ix+8*u,my},{ix-5*u,my+8*u},color);
      } else if (icon==1) {
        for (int k=-1;k<=1;++k) {
          const float y=my+k*6*u;
          d->AddLine({ix-8*u,y},{ix+8*u,y},color,1.45f*u);
          d->AddCircleFilled({ix+(k ? -3 : 3)*u,y},2.4f*u,color,16);
        }
      } else {
        d->AddRect({ix-9*u,my-5*u},{ix+9*u,my+7*u},color,2*u,0,1.5f*u);
        d->AddLine({ix-8*u,my-7.5f*u},{ix-u,my-7.5f*u},color,1.6f*u);
      }
      centered(font,pt,mx+13*u,my,width-44*u,color,label);
      return enabled && click;
    };
    const bool play=button("##start",x,playY,span,59*u,ready?"JOGAR":"ATUALIZAR PASTA",
                           ready?0:2,true,true);
    const float half=(span-12*u)*.5f;
    const bool settings=button("##settings",x,playY+71*u,half,51*u,"Ajustes",1,false,true);
    const bool scan=button("##files",cx+6*u,playY+71*u,half,51*u,
                           files_ ? "Atualizar" : "Arquivos",2,false,true);
    const auto limit = int(REXCVAR_GET(xowue2ios_guest_fps_cap));
    const auto scene = rex::cvar::Query<int32_t>("xowue2ios_scene_percent");
    const auto drawScale = REXCVAR_GET(resolution_scale);
    const auto effect = rex::cvar::Query<std::string>("present_effect");
    NSString* version = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"CFBundleVersion"];
    const std::string info = files_
        ? std::to_string(location_.payload.files)+" arquivos    ·    "+HumanSize(location_.payload.bytes)
          +(HasXexp() ? "    ·    Atualizado" : "    ·    Base")
        : (drawScale==1 && scene==100 && effect=="fsr" &&
             rex::cvar::Query<int32_t>("xowue2ios_fsr_output_limit")==1080 ?
             std::string("720p → 1080p") :
             (scene ? std::to_string((scene*720*drawScale+50)/100)+"p" : std::string("Auto")))
          +"    ·    "+std::to_string(limit)+" FPS    ·    "+
          (effect=="fsr"?"FSR 1":effect=="cas"?"CAS":"Bilinear");
    centered(medium,12.5f,cx,playY+151*u,span,mist,info.c_str());
    if (playY+181*u < h-34*u) {
      const auto build=std::string("BUILD  ")+(version ? version.UTF8String : "—");
      centered(medium,10,cx,playY+178*u,span,IM_COL32(117,140,160,255),build.c_str());
    }
    ImGui::End();
    ImGui::PopStyleVar();
    if (settings && open_settings_) { open_settings_(); return; }
    if (scan || (play && !ready)) {
      files_=!files_;
      Refresh(true);
      launch_error_.clear();
    }
    if (play && ready) starting_=true;
  }

 private:
  std::unique_ptr<rex::ui::ImmediateTexture> cover_;
  bool attempted_=false, starting_=false, files_=false;
  std::string path_text_;
  const char* RelativePathText() {
    path_text_=RelativeGamePath();
    return path_text_.c_str();
  }

  void StartGame() {
      Refresh(true);
      launch_error_.clear();
      if(!entrypoint_valid_||!entrypoint_matches_build_||!payload_ready_){
        launch_error_="O XEX não corresponde à build ou os dados estão incompletos.";
        return;
      }
      if(!PrepareEntrypointAtRoot(location_,&launch_error_))return;
      paths_.game_data_root=location_.root;
      REXLOG_INFO("Logan launcher: game launch root={}, files={}, bytes={}, xex_sha256={}",
                  location_.root.string(),location_.payload.files,
                  location_.payload.bytes,actual_xex_sha256_);
      cover_.reset();
      auto cont = std::move(resume_);
      auto p = std::move(paths_);
      Close();
      if (cont) cont(std::move(p));
  }

  bool HasXexp() const {
    const auto xexp = location_.companion_xexp.empty()
                          ? location_.root / "default.xexp"
                          : location_.companion_xexp;
    std::error_code error;
    return std::filesystem::is_regular_file(xexp, error) && !error;
  }

  std::string RelativeGamePath() const {
    const auto documents = DocumentsDirectory();
    const auto relative = location_.root.lexically_relative(documents);
    std::string label = relative.empty() ? "game/" : relative.generic_string();
    if (label.rfind("../", 0) == 0) {
      label = "pasta detectada automaticamente";
    }
    return "Arquivos / No Meu iPhone / " + label;
  }

  void RefreshWhenDue() {
    const auto now = std::chrono::steady_clock::now();
    if (last_scan_.time_since_epoch().count() == 0 ||
        now - last_scan_ >= std::chrono::seconds(payload_ready_ && entrypoint_matches_build_ ? 30 : 3)) {
      Refresh();
    }
  }

  void Refresh(bool force_xex_hash = false) {
    const auto previous_root = game_root_;
    const auto previous_entrypoint = location_.entrypoint;
    const auto previous_payload_files = location_.payload.files;
    const auto previous_payload_bytes = location_.payload.bytes;
    const auto previous_hash = actual_xex_sha256_;
    const bool was_present = entrypoint_present_;
    const bool was_valid = entrypoint_valid_;
    const bool was_compatible = entrypoint_matches_build_;
    const bool was_ready = payload_ready_;
    const auto documents = DocumentsDirectory();
    if (!documents.empty()) {
      location_ = ResolveGameLocation(documents);
      game_root_ = location_.root;
      paths_.game_data_root = game_root_;
    }
    std::error_code error;
    entrypoint_present_ =
        std::filesystem::is_regular_file(location_.entrypoint, error) && !error;
    entrypoint_valid_ =
        entrypoint_present_ && IsValidEntrypointFile(location_.entrypoint);
    payload_ready_ = location_.payload.files > 0 && location_.payload.bytes > 0;

    if (entrypoint_present_) {
      error.clear();
      const auto size = std::filesystem::file_size(location_.entrypoint, error);
      const bool size_ok = !error;
      error.clear();
      const auto modified =
          std::filesystem::last_write_time(location_.entrypoint, error);
      const bool modified_ok = !error;
      if (force_xex_hash || !size_ok || !modified_ok ||
          hashed_xex_path_ != location_.entrypoint ||
          hashed_xex_size_ != size || hashed_xex_modified_ != modified ||
          actual_xex_sha256_.empty()) {
        const auto digest = Sha256File(location_.entrypoint);
        actual_xex_sha256_ = digest.value_or("");
        hashed_xex_path_ = location_.entrypoint;
        hashed_xex_size_ = size_ok ? size : 0;
        hashed_xex_modified_ = modified;
      }
    } else {
      actual_xex_sha256_.clear();
      hashed_xex_path_.clear();
      hashed_xex_size_ = 0;
      hashed_xex_modified_ = {};
    }
    entrypoint_matches_build_ =
        entrypoint_valid_ && !ExpectedXexSha256().empty() &&
        actual_xex_sha256_ == ExpectedXexSha256();

    if (!has_logged_scan_ || previous_root != game_root_ ||
        previous_entrypoint != location_.entrypoint ||
        previous_payload_files != location_.payload.files ||
        previous_payload_bytes != location_.payload.bytes ||
        was_present != entrypoint_present_ || was_valid != entrypoint_valid_ ||
        was_compatible != entrypoint_matches_build_ ||
        previous_hash != actual_xex_sha256_ || was_ready != payload_ready_) {
      REXLOG_INFO("Wolverine launcher scan: xex_present={}, xex_valid={}, xex_build_match={}, xex_sha256={}, build_xex_sha256={}, payload_files={}, payload_bytes={}, root={}, source_xex={}",
                  entrypoint_present_, entrypoint_valid_,
                  entrypoint_matches_build_, actual_xex_sha256_,
                  ExpectedXexSha256(), location_.payload.files,
                  location_.payload.bytes, game_root_.string(),
                  location_.entrypoint.string());
      has_logged_scan_ = true;
    }
    last_scan_ = std::chrono::steady_clock::now();
  }

  rex::PathConfig paths_;
  std::function<void(rex::PathConfig)> resume_;
  std::function<void()> open_settings_;
  std::function<bool()> settings_open_;
  GameLocation location_{};
  std::filesystem::path game_root_;
  std::filesystem::path hashed_xex_path_;
  std::uintmax_t hashed_xex_size_ = 0;
  std::filesystem::file_time_type hashed_xex_modified_{};
  std::string actual_xex_sha256_;
  std::chrono::steady_clock::time_point last_scan_{};
  std::string launch_error_;
  bool entrypoint_present_ = false;
  bool entrypoint_valid_ = false;
  bool entrypoint_matches_build_ = false;
  bool payload_ready_ = false;
  bool has_logged_scan_ = false;
};

}  // namespace

class WolverineSettingsDialog final : public rex::ui::ImGuiDialog {
 public:
  WolverineSettingsDialog(rex::ui::ImGuiDrawer* drawer,
                          std::filesystem::path config_path,
                          std::function<void()> on_closed,
                          std::function<void()> on_quit)
      : ImGuiDialog(drawer),
        config_path_(std::move(config_path)),
        on_closed_(std::move(on_closed)),
        on_quit_(std::move(on_quit)) {
    SetDrawActive(false);
  }

  bool visible() const { return visible_; }

  void Toggle() {
    visible_ = !visible_;
    SetDrawActive(visible_);
    REXLOG_INFO("Wolverine settings dialog: visible={}", visible_);
    if (!visible_ && on_closed_) {
      on_closed_();
    }
  }

  bool WantsContinuousRepaint() const override { return visible_; }

 protected:
  void OnDraw(ImGuiIO& io) override {
    const ImVec2 screen = io.DisplaySize;
    if (screen.x <= 0.0f || screen.y <= 0.0f) {
      return;
    }

    const bool landscape = screen.x > screen.y;
    const float scale = std::min(WolverineUiScale(screen),screen.y/(landscape?390.f:715.f));
    const float margin = (landscape?48.f:18.f)*scale;
    const float top = (landscape?8.f:57.f)*scale;
    const float header_h = (landscape?42.f:50.f)*scale;
    const ImU32 panel = IM_COL32(7,14,22,255);
    const ImU32 card = IM_COL32(17,29,42,255);
    const ImU32 card_hover = IM_COL32(27,43,59,255);
    const ImU32 line = IM_COL32(46,63,80,255);
    const ImU32 muted = IM_COL32(172,191,208,255);
    const ImU32 white = IM_COL32(245,247,250,255);
    const ImU32 gold = IM_COL32(255,193,97,255);
    const ImU32 red = IM_COL32(241,116,99,255);

    ImGui::SetNextWindowPos(ImVec2(0.0f, 0.0f), ImGuiCond_Always);
    ImGui::SetNextWindowSize(screen, ImGuiCond_Always);
    ImGui::SetNextWindowFocus();
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.0f, 0.0f, 0.0f, 0.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0.0f, 0.0f));
    ImGui::Begin("##wolverine_settings", nullptr,
                 ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                     ImGuiWindowFlags_NoSavedSettings |
                     ImGuiWindowFlags_NoBackground);
    ImDrawList* draw = ImGui::GetWindowDrawList();
    draw->AddRectFilled(ImVec2(0.0f, 0.0f), screen, panel);
    DrawLabel(draw,imgui_drawer()->ui_font_bold(),24*scale,
              {margin,top+6*scale},white,"Ajustes");
    const ImVec2 close_pos(screen.x-margin-88*scale,top);
    if (DrawButton(draw,"##wolverine_settings_close","Concluir",close_pos,
                   {88*scale,40*scale},scale,true,false,true)) Toggle();

    ImVec2 content_min;
    float content_width = 0.0f;
    if (landscape) {
      const float nav_width = std::clamp(screen.x * 0.18f, 116.0f * scale,
                                         158.0f * scale);
      const float tabs_y = top + header_h + 6.0f * scale;
      const float tab_h = std::max(24.0f * scale, std::min(46.0f * scale,
          (screen.y - tabs_y - 58.0f * scale) / 5.0f));
      static constexpr const char* kTabs[] = {
          "Vídeo", "Controles", "Áudio e tato", "Sessão", "Avançado"};
      for (int i = 0; i < 5; ++i) {
        const ImVec2 pos(margin, tabs_y + float(i) * (tab_h + 6.0f * scale));
        if (DrawButton(draw, TabId(i), kTabs[i], pos,
                       ImVec2(nav_width, tab_h), scale, page_ == i, false,
                       true)) {
          page_ = i;
        }
      }
      content_min = ImVec2(margin + nav_width + 16.0f * scale,
                           top + header_h + 6.0f * scale);
      content_width = screen.x - content_min.x - margin;
    } else {
      const float tabs_y = top + header_h + 8.0f * scale;
      const float tab_gap = 5.0f * scale;
      const float tab_width =
          (screen.x - margin * 2.0f - tab_gap * 2.0f) / 3.0f;
      const float tab_height = 40.0f * scale;
      static constexpr const char* kTabs[] = {
          "Vídeo", "Controles", "Áudio e tato", "Sessão", "Avançado"};
      for (int i = 0; i < 5; ++i) {
        const bool lower = i >= 3;
        const float width = lower ? (screen.x - margin*2.0f-tab_gap)/2.0f : tab_width;
        const int column = lower ? i-3 : i;
        const ImVec2 pos(margin + float(column)*(width+tab_gap),
                         tabs_y + (lower ? tab_height+tab_gap : 0.0f));
        if (DrawButton(draw, TabId(i), kTabs[i], pos,
                       ImVec2(width, tab_height), scale, page_ == i,
                       false, true)) page_ = i;
      }
      content_min = ImVec2(margin, tabs_y + 2.0f*tab_height+tab_gap+10.0f*scale);
      content_width = screen.x - margin * 2.0f;
    }

    DrawPage(draw, screen, content_min, content_width, margin, scale, landscape,
             card, card_hover, line, muted, white, gold, red);
    const char* footer = notice_.empty()
                             ? "As alterações são salvas automaticamente."
                             : notice_.c_str();
    Fit(draw,imgui_drawer()->ui_font(),11*scale,
        {margin,screen.y-(landscape?29.f:49.f)*scale},screen.x-2*margin,muted,footer);
    ImGui::End();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor();
  }

 private:
  static const char* TabId(int index) {
    static constexpr const char* ids[] = {
        "##wolverine_tab_video", "##wolverine_tab_controls",
        "##wolverine_tab_audio", "##wolverine_tab_session",
        "##wolverine_tab_advanced"};
    return ids[std::clamp(index, 0, 4)];
  }

  bool HasCvar(const char* name) const {
    return rex::cvar::GetFlagInfo(name) != nullptr;
  }

  bool SetCvar(const char* name, const std::string& value) {
    if (!HasCvar(name)) {
      notice_ = "Esta opção não está disponível nesta build.";
      REXLOG_WARN("Wolverine settings: cvar ausente: {}", name);
      return false;
    }
    if (!rex::cvar::SetFlagByName(name, value)) {
      notice_ = "Não consegui aplicar esta opção.";
      REXLOG_WARN("Wolverine settings: falha ao alterar {}={}", name, value);
      return false;
    }
    rex::ui::SaveSimpleSettingsConfig(config_path_);
    notice_ = "Preferência salva.";
    REXLOG_INFO("Wolverine settings: {}={}", name, value);
    return true;
  }

  bool SetBool(const char* name, bool value) {
    return SetCvar(name, value ? "true" : "false");
  }

  static void Fit(ImDrawList* draw, ImFont* font,float size,ImVec2 pos,float width,
                  ImU32 color,const char* label) {
    if (!font) font=ImGui::GetFont();
    const float span=font->CalcTextSizeA(size,FLT_MAX,0,label).x;
    DrawLabel(draw,font,size*std::min(1.f,width/std::max(span,1.f)),pos,color,label);
  }

  void RowText(ImDrawList* d,ImVec2 p,float area,float h,float u,ImU32 c,
               ImU32 detail,const char* title,const char* description) {
    const float y=p.y+h*.5f;
    Fit(d,imgui_drawer()->ui_font_semibold(),14*u,{p.x+13*u,y-17*u},
        area-23*u,c,title);
    Fit(d,imgui_drawer()->ui_font(),11*u,{p.x+13*u,y+3*u},
        area-23*u,detail,description);
  }

  bool DrawButton(ImDrawList* draw, const char* id, const char* label,
                  const ImVec2& pos, const ImVec2& size, float scale,
                  bool selected, bool danger, bool enabled) {
    ImGui::SetCursorScreenPos(pos);
    const bool released = ImGui::InvisibleButton(id, size);
    const ImVec2 motion = ImGui::GetMouseDragDelta(ImGuiMouseButton_Left, 0.0f);
    const bool clicked = released && enabled &&
        motion.x * motion.x + motion.y * motion.y <= 64.0f * scale * scale;
    const bool hovered = ImGui::IsItemHovered();
    const bool active = ImGui::IsItemActive();
    const ImU32 fill = danger
                           ? (active ? HudColor(0.50f, 0.11f, 0.08f, 1.0f)
                                     : HudColor(0.31f, 0.08f, 0.07f, 1.0f))
                           : selected
                                 ? IM_COL32(255,193,97,255)
                                 : active ? IM_COL32(44,59,73,255)
                                 : hovered ? HudColor(0.15f, 0.16f, 0.17f, 1.0f)
                                           : IM_COL32(21,35,49,enabled ? 255 : 120);
    const ImU32 border = selected ? HudColor(0.89f, 0.66f, 0.34f, 0.95f)
                                  : IM_COL32(48,65,83,enabled ? 255 : 120);
    draw->AddRectFilled(pos, ImVec2(pos.x + size.x, pos.y + size.y), fill,
                        8.0f * scale);
    draw->AddRect(pos, ImVec2(pos.x + size.x, pos.y + size.y), border,
                  8.0f * scale, 0, 1.0f * scale);
    const float font_size = (size.x < 50*scale ? 19.f : 13.f) * scale;
    const ImVec2 text = imgui_drawer()->ui_font_semibold()->CalcTextSizeA(
        font_size, FLT_MAX, size.x - 8.0f * scale, label);
    draw->AddText(imgui_drawer()->ui_font_semibold(), font_size,
                  ImVec2(pos.x + (size.x - text.x) * 0.5f,
                         pos.y + (size.y - text.y) * 0.5f),
                  selected ? IM_COL32(8,15,23,255) : enabled ? HudColor(0.96f, 0.95f, 0.92f, 1.0f)
                          : HudColor(0.55f, 0.57f, 0.58f, 0.70f),
                  label);
    return clicked;
  }

  void DrawStepper(ImDrawList* draw, const ImVec2& pos, float width,
                   float height, float scale, const char* id,
                   const char* title, const char* description,
                   const std::string& value,
                   const std::function<void(int)>& change, ImU32 card,
                   ImU32 line, ImU32 muted, ImU32 white, ImU32 gold,
                   bool enabled = true) {
    const ImVec2 max(pos.x + width, pos.y + height);
    draw->AddRectFilled(pos, max, card, 10.0f * scale);
    draw->AddRect(pos, max, line, 10.0f * scale, 0, 0.9f * scale);
    const bool stacked = height>=78*scale && width<505*scale;
    const float button_w=41*scale;
    const float button_h=std::min(42*scale, height-(stacked?46:6)*scale);
    const float gap=6*scale;
    const float group_w=stacked ? width-24*scale : std::min(width*.55f,236*scale);
    const float group_x=max.x-group_w-12*scale;
    const float value_w=group_w-2*(button_w+gap);
    const float button_y=stacked ? max.y-button_h-7*scale : pos.y+(height-button_h)*.5f;
    RowText(draw,pos,stacked ? width : group_x-pos.x,stacked ? button_y-pos.y : height,
            scale,white,muted,title,description);
    const std::string left_id = std::string("##") + id + "_left";
    const std::string right_id = std::string("##") + id + "_right";
    if (DrawButton(draw, left_id.c_str(), "-", ImVec2(group_x, button_y),
                   ImVec2(button_w, button_h), scale, false, false, enabled)) {
      change(-1);
    }
    const ImVec2 value_min(group_x + button_w + gap, button_y);
    const ImVec2 value_max(value_min.x + value_w, button_y + button_h);
    auto* font=imgui_drawer()->ui_font_semibold();
    if (!font) font=ImGui::GetFont();
    float size=14*scale;
    size*=std::min(1.f,(value_w-2*scale)/std::max(1.f,font->CalcTextSizeA(size,FLT_MAX,0,value.c_str()).x));
    const auto box=font->CalcTextSizeA(size,FLT_MAX,0,value.c_str());
    draw->AddText(font,size,{value_min.x+(value_w-box.x)*.5f,
                  value_min.y+(button_h-box.y)*.5f},gold,value.c_str());
    if (DrawButton(draw, right_id.c_str(), "+",
                   ImVec2(value_max.x + gap, button_y),
                   ImVec2(button_w, button_h), scale, false, false, enabled)) {
      change(1);
    }
  }

  void DrawToggle(ImDrawList* draw, const ImVec2& pos, float width,
                  float height, float scale, const char* id,
                  const char* title, const char* description, bool value,
                  bool enabled, const std::function<void()>& toggle,
                  ImU32 card, ImU32 line, ImU32 muted, ImU32 white,
                  ImU32 gold) {
    const ImVec2 max(pos.x + width, pos.y + height);
    draw->AddRectFilled(pos, max, card, 10.0f * scale);
    draw->AddRect(pos, max, line, 10.0f * scale, 0, 0.9f * scale);
    RowText(draw,pos,width-75*scale,height,scale,white,muted,title,description);
    // Only the actual switch is interactive; no whole-card hit target.
    const ImVec2 track_size(58.0f * scale, std::min(30.0f * scale, height - 8.0f * scale));
    const ImVec2 track_pos(max.x - track_size.x - 14.0f * scale,
                           pos.y + (height - track_size.y) * 0.5f);
    const float hit=std::min(46.f*scale,height);
    ImGui::SetCursorScreenPos({track_pos.x,pos.y+(height-hit)*.5f});
    const bool released = ImGui::InvisibleButton(id,{track_size.x,hit});
    const ImVec2 motion = ImGui::GetMouseDragDelta(ImGuiMouseButton_Left, 0.0f);
    const bool clicked = released && enabled &&
        motion.x * motion.x + motion.y * motion.y <= 64.0f * scale * scale;
    const float radius = track_size.y * 0.5f;
    draw->AddRectFilled(track_pos, ImVec2(track_pos.x + track_size.x,
                       track_pos.y + track_size.y),
                       enabled && value ? gold
                                        : HudColor(0.16f, 0.17f, 0.18f, 1.0f), radius);
    draw->AddRect(track_pos, ImVec2(track_pos.x + track_size.x, track_pos.y + track_size.y),
                  enabled && value ? gold : line, radius);
    draw->AddCircleFilled(ImVec2(track_pos.x + (value ? track_size.x - radius : radius),
                         track_pos.y + radius), std::max(1.0f, radius - 3.0f * scale),
                         enabled ? (value ? IM_COL32(18,26,35,255) : white) : muted, 32);
    if (clicked && toggle) toggle();
  }

  void DrawAction(ImDrawList* draw, const ImVec2& pos, float width,
                  float height, float scale, const char* id,
                  const char* title, const char* description, bool danger,
                  const std::function<void()>& action, ImU32 card,
                  ImU32 line, ImU32 muted, ImU32 white, ImU32 gold,
                  ImU32 red) {
    ImGui::SetCursorScreenPos(pos);
    const bool released = ImGui::InvisibleButton(id, ImVec2(width, height));
    const ImVec2 motion = ImGui::GetMouseDragDelta(ImGuiMouseButton_Left, 0.0f);
    const bool clicked = released &&
        motion.x * motion.x + motion.y * motion.y <= 64.0f * scale * scale;
    const bool hovered = ImGui::IsItemHovered();
    const bool active = ImGui::IsItemActive();
    const ImVec2 max(pos.x + width, pos.y + height);
    const ImU32 fill = danger
                           ? (active ? HudColor(0.40f, 0.09f, 0.07f, 1.0f)
                                     : HudColor(0.20f, 0.055f, 0.050f, 1.0f))
                           : active ? HudColor(0.18f, 0.13f, 0.10f, 1.0f)
                           : hovered ? HudColor(0.105f, 0.108f, 0.110f, 1.0f)
                                     : card;
    draw->AddRectFilled(pos, max, fill, 10.0f * scale);
    draw->AddRect(pos, max, danger ? HudColor(0.67f, 0.24f, 0.17f, 0.9f)
                                   : line,
                  10.0f * scale, 0, 0.9f * scale);
    RowText(draw,pos,width-38*scale,height,scale,danger?red:white,muted,title,description);
    DrawLabel(draw, imgui_drawer()->ui_font_bold(), 18.0f * scale,
              ImVec2(max.x - 31.0f * scale, pos.y + (height - 23.0f * scale) * 0.5f),
              danger ? red : gold, ">");
    if (clicked && action) {
      action();
    }
  }

  void DrawPage(ImDrawList* draw, ImVec2 screen, ImVec2 content_min,
                float content_width, float margin, float scale, bool landscape,
                ImU32 card, ImU32 card_hover, ImU32 line, ImU32 muted,
                ImU32 white, ImU32 gold, ImU32 red) {
    const int row_count = page_==1 ? 4 : page_==3 ? 3 : page_==4 ? 6 : 5;
    const float rows_y = content_min.y;
    const float available = screen.y-(landscape?34.f:58.f)*scale-rows_y;
    const float gap=(landscape?5.f:8.f)*scale;
    const float raw_height =
        (available - gap * float(row_count - 1)) / float(row_count);
    const float max_height =
        landscape ? 78.0f * scale
        : row_count == 2 ? 250.0f * scale
        : row_count == 3 ? 184.0f * scale
                         : 152.0f * scale;
    const float row_height =
        std::min(raw_height,max_height);
    const auto row_pos = [&](int row) {
      return ImVec2(content_min.x,
                    rows_y + float(row) * (row_height + gap));
    };

    if (page_ == 0) {
      // Scene size is distinct from both VdQueryVideoMode and the output filter.
      struct Profile { int percent, scale; const char* label; bool fsr = false; };
      static constexpr Profile profiles[] = {
          {0,1,"Auto · 540–720p"}, {67,1,"SD · ~480p"}, {75,1,"540p"},
          {85,1,"612p"}, {100,1,"HD · 720p"}, {100,1,"Full HD · FSR 1",true},
          {75,2,"1080p 3D · 2×"},
          {100,2,"QHD · 1440p"}, {100,3,"4K · 2160p"}};
      const int scene = REXCVAR_GET(xowue2ios_scene_percent);
      const int draw_factor = REXCVAR_GET(resolution_scale);
      const bool fsr_hd = rex::cvar::Query<std::string>("present_effect") == "fsr" &&
          rex::cvar::Query<int32_t>("xowue2ios_fsr_output_limit") == 1080;
      int selection = 4;
      for (int i=0; i<int(std::size(profiles)); ++i)
        if (profiles[i].percent==scene && profiles[i].scale==draw_factor && (!profiles[i].fsr || fsr_hd)) selection=i;
      const char* detail = selection==0 ? "Varia entre 75 e 100% conforme o tempo de quadro." :
          profiles[selection].fsr ? "Cena 720p ampliada para 1080p. Menor carga na GPU." :
          draw_factor>1 ? "Custo alto. A escala 2× usa buffers 1440p." :
          "Alvo da cena sobre base 720p. Trocar escala exige reinício.";
      DrawStepper(draw,row_pos(0),content_width,row_height,scale,"scene",
          "Resolução da cena",detail,profiles[selection].label,
          [this,selection](int delta) {
            int index=std::clamp(selection+delta,0,int(std::size(profiles))-1);
            if (index==selection) return;
            const auto profile=profiles[index];
            const auto value=std::to_string(profile.scale);
            const int was=REXCVAR_GET(resolution_scale);
            if (g_wolverine_guest_started && profile.scale!=was) {
              notice_="Troque a escala no launcher e reabra o app.";
              return;
            }
            if (!rex::cvar::SetFlagByName("resolution_scale",value) ||
                !rex::cvar::SetFlagByName("draw_resolution_scale_x",value) ||
                !rex::cvar::SetFlagByName("draw_resolution_scale_y",value)) {
              const auto rollback=std::to_string(was);
              for (const char* key : {"resolution_scale","draw_resolution_scale_x","draw_resolution_scale_y"})
                rex::cvar::SetFlagByName(key,rollback);
              notice_="Esta escala não está disponível.";
              return;
            }
            if (profile.fsr) {
              if (!SetCvar("xowue2ios_fsr_output_limit","1080") ||
                  !SetCvar("present_effect","fsr")) return;
            } else if (profiles[selection].fsr && profile.scale==1 && profile.percent==100) {
              if (!SetCvar("present_effect","cas")) return;
            }
            if (SetCvar("xowue2ios_scene_percent",std::to_string(profile.percent))) {
              PublishEnginePreferences(false);
              notice_=was==profile.scale && !profile.fsr && !profiles[selection].fsr ? "Resolução da cena salva." :
                  "Escala salva. Reabra o app para ativar.";
            }
          },card,line,muted,white,gold);
      const int cap=int(REXCVAR_GET(xowue2ios_guest_fps_cap));
      const int cap_index=cap >= 120 ? 2 : cap >= 60 ? 1 : 0;
      static constexpr const char* rates[]={"30 FPS","60 FPS","120 FPS · Teste"};
      DrawStepper(draw,row_pos(1),content_width,row_height,scale,"fps",
          "Meta de quadros",cap_index==2 ? "ProMotion experimental. Sem interpolação." :
          "A proteção térmica pode reduzir a meta.",rates[cap_index],
          [this,cap_index](int dir) {
            const int chosen=std::clamp(cap_index+dir,0,HighRefreshAvailable()?2:1);
            if (SetCvar("xowue2ios_guest_fps_cap",std::to_string(30 << chosen)))
              PublishEnginePreferences(!g_wolverine_guest_started);
          },card,line,muted,white,gold);
      // Real Xbox guest video mode through the pinned VdQueryVideoMode;
      // independent from internal draw resolution. UE3 can still use 720p.
      struct GuestMode { int32_t w,h; const char* text; };
      static constexpr GuestMode kModes[]={
        {640,480,"480p  |  640x480"},{960,540,"540p  |  960x540"},
        {1280,720,"720p  |  1280x720"},{1600,900,"900p  |  1600x900"},
        {1920,1080,"1080p  |  1920x1080"}};
      const int32_t gw=rex::cvar::Query<int32_t>("video_mode_width");
      const int32_t gh=rex::cvar::Query<int32_t>("video_mode_height");
      int mode_index=2;
      for(int i=0;i<int(std::size(kModes));++i) {
        if(kModes[i].w==gw && kModes[i].h==gh){mode_index=i;break;}
      }
      DrawStepper(draw,row_pos(3),content_width,row_height,scale,"video_mode",
          "Vídeo do Xbox","Modo informado ao jogo. Use 720p como base.",
          kModes[mode_index].text,
          [this,mode_index](int dir){
            int i=std::clamp(mode_index+dir,0,int(std::size(kModes))-1);
            if(i==mode_index)return;
            bool a=SetCvar("video_mode_width",std::to_string(kModes[i].w));
            bool b=SetCvar("video_mode_height",std::to_string(kModes[i].h));
            if(a&&b){
              notice_="Modo Xbox salvo. Reinicie a sessão.";
              REXLOG_INFO("Wolverine selected Xbox video mode {}x{}",
                          kModes[i].w,kModes[i].h);
            }
          },card,line,muted,white,gold);
      static constexpr const char* kUpscaleLabels[] = {
          "Bilinear | Rápido", "CAS | Nitidez", "FSR 1 | 1080p", "FSR 1 | Tela nativa"};
      const auto upscale = rex::cvar::Query<std::string>("present_effect");
      const int32_t fsr_limit = rex::cvar::Query<int32_t>("xowue2ios_fsr_output_limit");
      int upscale_index = upscale == "cas" ? 1 : upscale == "fsr" ? (fsr_limit ? 2 : 3) : 0;
      const bool pending = upscale != g_wolverine_startup_present_effect ||
          (upscale == "fsr" && fsr_limit != g_wolverine_startup_fsr_limit);
      const std::string effect_desc = "Ativo ao abrir: " + g_wolverine_startup_present_effect +
          (g_wolverine_startup_present_effect == "fsr" ?
            (g_wolverine_startup_fsr_limit ? " 1080p" : " tela nativa") : "") +
          (pending ? " | Reinicie o app." : " | Saída, não resolução 3D.");
      DrawStepper(draw, row_pos(2), content_width, row_height, scale, "upscaling",
          "Filtro de saída", effect_desc.c_str(),
          kUpscaleLabels[upscale_index],
          [this, upscale_index](int direction) {
            static constexpr const char* values[] = {"bilinear", "cas", "fsr", "fsr"};
            int index = std::clamp(upscale_index + direction, 0, 3);
            if (index == upscale_index) return;
            if (index >= 2 && !SetCvar("xowue2ios_fsr_output_limit", index == 3 ? "0" : "1080")) return;
            if (SetCvar("present_effect", values[index]))
              notice_ = "Upscaling salvo. Reinicie o app.";
          }, card, line, muted, white, gold);

      // Vulkan binding reuse uses the SDK's validated shader/texture
      // identity guards. Inert draws must also lack depth/stencil/occlusion.
      const bool cache_available =
          HasCvar("vulkan_reuse_transient_texture_descriptors") &&
          HasCvar("vulkan_reuse_unchanged_draw_bindings") &&
          HasCvar("vulkan_skip_inert_no_pixel_draws");
      const bool optimized =
          cache_available &&
          rex::cvar::Query<bool>("vulkan_reuse_transient_texture_descriptors") &&
          rex::cvar::Query<bool>("vulkan_reuse_unchanged_draw_bindings") &&
          rex::cvar::Query<bool>("vulkan_skip_inert_no_pixel_draws");
      DrawToggle(
          draw, row_pos(4), content_width, row_height, scale,
          "##wolverine_vulkan_optimization", "Aceleração Vulkan",
          "Experimental. Desative se houver falhas gráficas.",
          optimized, cache_available,
          [this, cache_available, optimized] {
            if (!cache_available) return;
            const bool enable = !optimized;
            SetBool("vulkan_reuse_transient_texture_descriptors", enable);
            SetBool("vulkan_reuse_unchanged_draw_bindings", enable);
            SetBool("vulkan_skip_inert_no_pixel_draws", enable);
            REXLOG_INFO("Wolverine Vulkan optimizations enabled={}", enable);
          }, card, line, muted, white, gold);
      return;
    }

    if (page_ == 4) {
      const bool pause = REXCVAR_GET(xowue2ios_cooperative_wait);
      DrawToggle(draw,row_pos(4),content_width,row_height,scale,
          "##cooperative","Espera da GPU","Pausa curta quando o jogo consulta a mesma fila.",
          pause,true,[this,pause]{
            if (SetBool("xowue2ios_cooperative_wait",!pause)) PublishEnginePreferences(false);
          },card,line,muted,white,gold);
      constexpr const char* kBatch = "xowue2ios_batch_pass_uploads";
      const bool available = HasCvar(kBatch);
      const bool enabled = available && rex::cvar::Query<bool>(kBatch);
      const bool before_game = !g_wolverine_guest_started;
      DrawToggle(draw,row_pos(0),content_width,row_height,scale,
          "##wolverine_batch_uploads", "Transferências por passe",
          before_game ? "Experimental: agrupa uploads sem cortar o passe."
                      : "Encerre e reabra o app para mudar esta opção.",
          enabled, available && before_game,
          [this,enabled] {
            if (g_wolverine_guest_started) return;
            if (SetBool("xowue2ios_batch_pass_uploads",!enabled))
              notice_ = !enabled ? "Teste ativo na próxima sessão de jogo."
                                 : "Caminho seguro restaurado.";
          },card,line,muted,white,gold);

      const int status=xowue2ios_metal_probe_status();
      std::string probe_desc;
      switch(status) {
        case 1: probe_desc="Executando teste isolado na GPU...";break;
        case 2: probe_desc="Teste aprovado: "+
            std::to_string(xowue2ios_metal_probe_gpu_ms()).substr(0,5)+" ms de GPU.";break;
        case 3: probe_desc="Teste falhou. Consulte o log da sessão.";break;
        default:probe_desc="320x180 -> 640x360. Teste, não upscaling do jogo.";break;
      }
      if (!before_game) probe_desc="Disponível antes de iniciar o jogo.";
      DrawAction(draw,row_pos(1),content_width,row_height,scale,
          "##wolverine_metal_probe","Testar MetalFX Spatial",
          probe_desc.c_str(),false,
          [this]{
            if (g_wolverine_guest_started) {
              notice_="Encerre e reabra o app para testar MetalFX.";
              return;
            }
            if(xowue2ios_metal_probe_status()==1) return;
            xowue2ios_metal_probe();
            notice_="Teste MetalFX solicitado; resultado nesta tela e no log.";
          },card,line,muted,white,gold,red);

      const bool clears_available = HasCvar("vulkan_deferred_resolve_clears");
      const bool clears_enabled = clears_available &&
          rex::cvar::Query<bool>("vulkan_deferred_resolve_clears");
      DrawToggle(draw,row_pos(2),content_width,row_height,scale,
          "##wolverine_deferred_clears", "Limpezas de render target agrupadas",
          before_game ? "Experimental: evita passes separados quando seguro."
                      : "Reabra o app para alterar.",
          clears_enabled, clears_available && before_game,
          [this,clears_enabled]{
            if (!g_wolverine_guest_started)
              SetBool("vulkan_deferred_resolve_clears",!clears_enabled);
          },card,line,muted,white,gold);
      const bool push_available = HasCvar("vulkan_push_constants_descriptors");
      const bool push_enabled = push_available &&
          rex::cvar::Query<bool>("vulkan_push_constants_descriptors");
      DrawToggle(draw,row_pos(3),content_width,row_height,scale,
          "##wolverine_push_descriptors", "Descritores de constantes diretos",
          before_game ? "Reduz alocação por draw; requer suporte do driver."
                      : "Reabra o app para alterar.",
          push_enabled, push_available && before_game,
          [this,push_enabled] {
            if (!g_wolverine_guest_started)
              SetBool("vulkan_push_constants_descriptors",!push_enabled);
          },card,line,muted,white,gold);
      DrawAction(draw,row_pos(5),content_width,row_height,scale,
          "##wolverine_advanced_safe","Restaurar modo seguro",
          "Restaura 720p, 30 FPS e desativa atalhos experimentais.",false,
          [this]{
            if(g_wolverine_guest_started){
              notice_="Encerre e reabra o app antes de restaurar.";
              return;
            }
            bool ok=SetBool("xowue2ios_batch_pass_uploads",false);
            ok=SetBool("vulkan_deferred_resolve_clears",false)&&ok;
            ok=SetBool("vulkan_push_constants_descriptors",false)&&ok;
            ok=SetBool("vulkan_reuse_transient_texture_descriptors",false)&&ok;
            ok=SetBool("vulkan_reuse_unchanged_draw_bindings",false)&&ok;
            ok=SetBool("vulkan_skip_inert_no_pixel_draws",false)&&ok;
            ok=SetBool("xowue2ios_cooperative_wait",false)&&ok;
            for (const char* key : {"resolution_scale","draw_resolution_scale_x","draw_resolution_scale_y"})
              ok=SetCvar(key,"1")&&ok;
            ok=SetCvar("video_mode_width","1280")&&ok;
            ok=SetCvar("video_mode_height","720")&&ok;
            ok=SetCvar("xowue2ios_scene_percent","100")&&ok;
            ok=SetCvar("xowue2ios_guest_fps_cap","30")&&ok;
            PublishEnginePreferences(true);
            if(ok)notice_="720p e 30 FPS salvos. Reabra o app.";
          },card,line,muted,white,gold,red);
      return;
    }

    if (page_ == 1) {
      const bool touch_enabled =
          rex::cvar::Query<bool>("touch_controls");
      DrawToggle(
          draw, row_pos(0), content_width, row_height, scale,
          "##wolverine_touch_enabled", "HUD tátil",
          "Exibe e ativa os controles na tela.",
          touch_enabled, true,
          [this, touch_enabled] { SetBool("touch_controls", !touch_enabled); },
          card, line, muted, white, gold);

      static constexpr double kOpacity[] = {0.60, 0.85, 1.00, 1.25, 1.50};
      static constexpr const char* kOpacityLabels[] = {
          "60%", "85%", "100%", "125%", "150%"};
      const double opacity = rex::cvar::Query<double>("touch_opacity");
      int opacity_index = 2;
      double opacity_delta = std::abs(opacity - kOpacity[0]);
      for (int i = 1; i < 5; ++i) {
        const double delta = std::abs(opacity - kOpacity[i]);
        if (delta < opacity_delta) {
          opacity_index = i;
          opacity_delta = delta;
        }
      }
      DrawStepper(
          draw, row_pos(1), content_width, row_height, scale, "opacity",
          "Opacidade dos controles", "Ajusta a visibilidade do HUD sobre a imagem.",
          kOpacityLabels[opacity_index],
          [this](int direction) {
            static constexpr double values[] = {0.60, 0.85, 1.00, 1.25, 1.50};
            const double current = rex::cvar::Query<double>("touch_opacity");
            int old_index = 0;
            for (int i = 1; i < 5; ++i) {
              if (std::abs(current - values[i]) <
                  std::abs(current - values[old_index])) {
                old_index = i;
              }
            }
            const int index = std::clamp(old_index + direction, 0, 4);
            SetCvar("touch_opacity", std::to_string(values[index]));
          },
          card, line, muted, white, gold);

      DrawAction(
          draw, row_pos(2), content_width, row_height, scale,
          "##wolverine_edit_hud", "Editar posição dos controles",
          "Arraste os botões; use Concluído para voltar ao jogo.", false,
          [this] {
            rex::input::touch::SetTouchLayoutEditing(true);
            Toggle();
          },
          card, line, muted, white, gold, red);
      DrawAction(
          draw, row_pos(3), content_width, row_height, scale,
          "##wolverine_reset_hud", "Restaurar HUD padrão",
          "Reposiciona os controles e salva o layout original.", false,
          [] {
            rex::input::touch::ResetTouchLayout();
            FitTouchLayoutToGameViewport(ImGui::GetIO().DisplaySize);
            rex::input::touch::SaveTouchLayout();
          },
          card, line, muted, white, gold, red);
      return;
    }

    if (page_ == 2) {
      const bool has_mute = HasCvar("audio_mute");
      const bool muted_audio =
          has_mute && rex::cvar::Query<bool>("audio_mute");
      DrawToggle(
          draw, row_pos(0), content_width, row_height, scale,
          "##wolverine_audio_mute", "Silenciar áudio",
          "Ativa ou desativa o som imediatamente.",
          muted_audio, has_mute,
          [this, has_mute, muted_audio] {
            if (has_mute) SetBool("audio_mute", !muted_audio);
          },
          card, line, muted, white, gold);

      const bool has_audio_frames = HasCvar("audio_device_sample_frames");
      static constexpr int32_t kAudioFrames[] = {0, 512, 1024, 2048};
      static constexpr const char* kAudioLabels[] = {
          "Automático", "512  ·  baixa latência", "1024", "2048  ·  estável"};
      const int32_t current_frames =
          has_audio_frames
              ? rex::cvar::Query<int32_t>("audio_device_sample_frames")
              : 0;
      int audio_index = 0;
      for (int i = 1; i < 4; ++i) {
        if (kAudioFrames[i] == current_frames) audio_index = i;
      }
      DrawStepper(
          draw, row_pos(1), content_width, row_height, scale, "audio_buffer",
          "Latência de áudio",
          "Buffers maiores podem ajudar se o áudio apresentar cortes.",
          has_audio_frames ? kAudioLabels[audio_index] : "Indisponível",
          [this, has_audio_frames](int direction) {
            if (!has_audio_frames) return;
            static constexpr int32_t values[] = {0, 512, 1024, 2048};
            const int32_t current =
                rex::cvar::Query<int32_t>("audio_device_sample_frames");
            int old_index = 0;
            for (int i = 1; i < 4; ++i) {
              if (values[i] == current) old_index = i;
            }
            const int index = std::clamp(old_index + direction, 0, 3);
            SetCvar("audio_device_sample_frames",
                    std::to_string(values[index]));
          },
          card, line, muted, white, gold, has_audio_frames);
      const bool rumble = rex::cvar::Query<bool>("hid_rumble_enabled");
      DrawToggle(draw, row_pos(2), content_width, row_height, scale,
          "##rumble_enabled", "Vibração do jogo", "Ativa os efeitos enviados pelo Wolverine.",
          rumble, true, [this, rumble] {
            if (SetBool("hid_rumble_enabled", !rumble) && rumble)
              xowue2ios_phone_rumble(0, 0);
          }, card, line, muted, white, gold);
      const int route = std::clamp(rex::cvar::Query<int32_t>("xowue2ios_rumble_route"), 0, 2);
      static constexpr const char* routes[] = {"Automático", "iPhone", "Controle"};
      DrawStepper(draw, row_pos(3), content_width, row_height, scale, "rumble_route",
          "Destino da vibração", "Auto: controle com motor; senão iPhone. Sem controle: iPhone.",
          routes[route], [this, route](int direction) {
            int next = std::clamp(route + direction, 0, 2);
            if (next != route && SetCvar("xowue2ios_rumble_route", std::to_string(next)))
              xowue2ios_phone_rumble(0, 0);
          }, card, line, muted, white, gold);
      const int strength = int(rex::cvar::Query<uint32_t>("hid_rumble_scale"));
      DrawStepper(draw, row_pos(4), content_width, row_height, scale, "rumble_strength",
          "Intensidade", "Ajuste de 25% a 100% do efeito original.",
          std::to_string(strength) + "%", [this, strength](int direction) {
            SetCvar("hid_rumble_scale", std::to_string(std::clamp(strength + 25 * direction, 25, 100)));
          }, card, line, muted, white, gold);
      return;
    }

      const bool has_counter = HasCvar("show_fps_counter");
      DrawToggle(
          draw, row_pos(0), content_width, row_height, scale, "##wolverine_fps",
          "Contador de FPS", "Mostra a taxa de quadros durante o jogo.",
          has_counter && rex::cvar::Query<bool>("show_fps_counter"),
          has_counter,
          [this, has_counter] {
            if (has_counter) {
              SetBool("show_fps_counter",
                      !rex::cvar::Query<bool>("show_fps_counter"));
            }
          },
          card, line, muted, white, gold);
    DrawAction(
        draw, row_pos(1), content_width, row_height, scale,
        "##wolverine_continue", "Continuar jogando",
        "Fecha os ajustes e retorna à tela atual.", false,
        [this] { Toggle(); }, card_hover, line, muted, white, gold, red);
    DrawAction(
        draw, row_pos(2), content_width, row_height, scale,
        "##wolverine_quit", "Encerrar sessão",
        "Fecha o port e retorna ao aplicativo que o iniciou.", true,
        [this] {
          rex::ui::SaveSimpleSettingsConfig(config_path_);
          if (on_quit_) on_quit_();
        },
        card, line, muted, white, gold, red);
  }

  std::filesystem::path config_path_;
  std::function<void()> on_closed_;
  std::function<void()> on_quit_;
  std::string notice_;
  int page_ = 0;
  bool visible_ = false;
};

// Wolverine saves belong to XAM content (00000001), not to a temporary GPU
// cache. Audit the actual XAM profile layout and snapshot completed saves ONLY
// before the guest starts, while no game thread can be writing those files.
// This is a safety backup, not a substitute for a successful XAM save call.
struct WolverineDataAudit {
  bool user_writable = false;
  size_t save_files = 0;
  uintmax_t save_bytes = 0;
  bool backup_created = false;
  std::string backup_message;
};

WolverineDataAudit AuditAndBackupWolverineSaves(
    const std::filesystem::path& documents) {
  WolverineDataAudit report;
  const auto root = documents / "user";
  std::error_code ec;
  std::filesystem::create_directories(root, ec);
  if (ec) {
    report.backup_message = "Não foi possível criar a pasta de saves";
    return report;
  }
  const auto probe = root / ".wolverine_write_probe";
  {
    std::ofstream out(probe, std::ios::binary | std::ios::trunc);
    if (out) {
      out.put('W');
      out.flush();
      report.user_writable = out.good();
    }
  }
  std::filesystem::remove(probe, ec);
  ec.clear();

  std::vector<std::pair<std::filesystem::path, std::filesystem::path>> files;
  // Include per-file modification timestamps in the snapshot signature.
  // Apple's file_clock uses a potentially negative epoch; a max-of-positive
  // timestamps would silently miss updates when save size is unchanged.
  uint64_t change_signature = 1469598103934665603ull;
  constexpr uintmax_t kMaxSafeBackupBytes = 128ull * 1024 * 1024;
  constexpr size_t kMaxSafeBackupFiles = 4000;
  std::filesystem::directory_iterator accounts(
      root, std::filesystem::directory_options::skip_permission_denied, ec);
  for (const auto& account : accounts) {
    if (!account.is_directory(ec) || ec) { ec.clear(); continue; }
    const auto title = account.path() / "41560816";
    for (const auto& relative : {"00000001", "Headers/00000001"}) {
      const auto folder = title / relative;
      ec.clear();
      if (!std::filesystem::is_directory(folder, ec)) { ec.clear(); continue; }
      std::filesystem::recursive_directory_iterator itr(
          folder, std::filesystem::directory_options::skip_permission_denied, ec);
      for (auto end = std::filesystem::recursive_directory_iterator();
           itr != end && !ec; itr.increment(ec)) {
        if (!itr->is_regular_file(ec) || ec) { ec.clear(); continue; }
        const auto bytes = itr->file_size(ec);
        if (ec) { ec.clear(); continue; }
        ++report.save_files;
        report.save_bytes += bytes;
        if (files.size() < kMaxSafeBackupFiles &&
            report.save_bytes <= kMaxSafeBackupBytes) {
          const auto rel = std::filesystem::relative(itr->path(), root, ec);
          if (!ec && !rel.empty()) {
            files.emplace_back(itr->path(), rel);
            const auto modified = itr->last_write_time(ec);
            if (!ec) {
              const auto ticks = modified.time_since_epoch().count();
              change_signature ^= uint64_t(ticks);
              change_signature *= 1099511628211ull;
              change_signature ^= uint64_t(bytes);
              change_signature *= 1099511628211ull;
              change_signature ^= uint64_t(
                  std::hash<std::string>{}(rel.string()));
              change_signature *= 1099511628211ull;
            }
            ec.clear();
          }
        }
      }
      ec.clear();
    }
  }
  if (!report.user_writable) {
    report.backup_message = "Pasta de saves sem permissão de escrita";
    return report;
  }
  if (report.save_files == 0) {
    report.backup_message = "Nenhum pacote de save criado pelo jogo ainda";
    return report;
  }
  if (files.size() != report.save_files ||
      report.save_bytes > kMaxSafeBackupBytes) {
    report.backup_message = "Save grande demais para backup automático seguro";
    return report;
  }
  const auto backups = documents / "WolverineSaveBackups";
  std::filesystem::create_directories(backups, ec);
  if (ec) {
    report.backup_message = "Falha ao preparar backup dos saves";
    return report;
  }
  const std::string signature =
      std::to_string(report.save_files) + ":" +
      std::to_string(report.save_bytes) + ":" +
      std::to_string(change_signature);
  const auto marker = backups / "last-signature.txt";
  {
    std::ifstream in(marker);
    std::string previous;
    if (in && std::getline(in, previous) && previous == signature) {
      report.backup_message = "Saves inalterados; backup anterior preservado";
      return report;
    }
  }
  const auto stamp = std::chrono::system_clock::to_time_t(
      std::chrono::system_clock::now());
  const auto final_path = backups / ("save-" + std::to_string(stamp));
  const auto staging = backups / ("pending-" + std::to_string(stamp));
  std::filesystem::create_directories(staging, ec);
  if (ec) return report;
  for (const auto& item : files) {
    const auto destination = staging / item.second;
    std::filesystem::create_directories(destination.parent_path(), ec);
    if (!ec) std::filesystem::copy_file(
        item.first, destination, std::filesystem::copy_options::none, ec);
    if (ec) break;
  }
  if (!ec) std::filesystem::rename(staging, final_path, ec);
  if (ec) {
    std::error_code cleanup;
    std::filesystem::remove_all(staging, cleanup);
    report.backup_message = "Falha no backup; save original preservado";
    return report;
  }
  {
    std::ofstream out(marker, std::ios::trunc);
    out << signature << "\n";
  }
  report.backup_created = true;
  report.backup_message = "Cópia de segurança salva em WolverineSaveBackups";
  return report;
}

WolverineDataAudit g_wolverine_data_audit;

void PreparePersistentWolverineShaderCache(
    const std::filesystem::path& old_cache,
    const std::filesystem::path& persistent_cache) {
  std::error_code ec;
  std::filesystem::create_directories(persistent_cache, ec);
  if (ec) {
    std::fprintf(stderr, "Wolverine: persistent shader folder unavailable: %s\n",
                 ec.message().c_str());
    return;
  }
  // Copy only the shader data, not disposable unrelated GPU caches. Never
  // overwrite existing shader storage or content generated by this build.
  const auto old_shaders = old_cache / "shaders";
  const auto new_shaders = persistent_cache / "shaders";
  if (!std::filesystem::exists(old_shaders, ec)) return;
  ec.clear();
  std::filesystem::copy(old_shaders, new_shaders,
      std::filesystem::copy_options::recursive |
      std::filesystem::copy_options::skip_existing, ec);
  if (ec) std::fprintf(stderr,
      "Wolverine: old shader cache migration incomplete: %s\n",
      ec.message().c_str());
}

// Process-lifetime UIKit observers: LiveContainer can send UIKit lifecycle
// notifications independently of SDL's window events.
static std::atomic<bool> g_wolverine_gpu_foreground{true};
static std::atomic<uint64_t> g_wolverine_lifecycle_epoch{0};
extern "C" void xowue2ios_clear_touch_input();
static void InstallWolverineLifecycleObservers() {
  static dispatch_once_t once;
  dispatch_once(&once, ^{
    dispatch_async(dispatch_get_main_queue(), ^{
      NSNotificationCenter* center = NSNotificationCenter.defaultCenter;
      auto update = [](bool active) {
        if (g_wolverine_gpu_foreground.exchange(active, std::memory_order_acq_rel) != active)
          g_wolverine_lifecycle_epoch.fetch_add(1, std::memory_order_release);
        if (!active) xowue2ios_clear_touch_input();
        rex::graphics::SetAppForeground(active);
        xowue2ios_haptics_active(active);
      };
      update(UIApplication.sharedApplication.applicationState != UIApplicationStateBackground);
      [center addObserverForName:UIApplicationWillResignActiveNotification object:nil
                            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
        update(false);
        REXLOG_INFO("Wolverine lifecycle: GPU suspended before background");
      }];
      // SDL resumes presentation at WILL_ENTER_FOREGROUND. Unpark the
      // submission worker at the same boundary, keeping rumble off until active.
      [center addObserverForName:UIApplicationWillEnterForegroundNotification object:nil
                            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
        if (!g_wolverine_gpu_foreground.exchange(true, std::memory_order_acq_rel))
          g_wolverine_lifecycle_epoch.fetch_add(1, std::memory_order_release);
        rex::graphics::SetAppForeground(true);
        REXLOG_INFO("Logan startup: GPU foreground transition");
      }];
      [center addObserverForName:UIApplicationDidEnterBackgroundNotification object:nil
                            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
        update(false);
      }];
      [center addObserverForName:UISceneDidActivateNotification object:nil
                            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification* n) {
        UIScene* scene = (UIScene*)n.object;
        if ([scene isKindOfClass:[UIWindowScene class]] &&
            scene.activationState == UISceneActivationStateForegroundActive &&
            UIApplication.sharedApplication.applicationState != UIApplicationStateBackground)
          update(true);
      }];
      [center addObserverForName:UIApplicationDidBecomeActiveNotification object:nil
                            queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
        update(true);
        REXLOG_INFO("Wolverine lifecycle: GPU foreground resumed");
      }];
    });
  });
}
extern "C" uint64_t xowue2ios_lifecycle_epoch() {
  return g_wolverine_lifecycle_epoch.load(std::memory_order_acquire);
}
extern "C" bool xowue2ios_gpu_foreground() {
  return g_wolverine_gpu_foreground.load(std::memory_order_acquire);
}
extern "C" double xowue2ios_effective_fps_cap(double requested) {
  using Clock = std::chrono::steady_clock;
  static thread_local auto last_sample = Clock::time_point{};
  static thread_local auto last_report = Clock::time_point{};
  static thread_local auto cool_since = Clock::time_point{};
  static thread_local auto serious_since = Clock::time_point{};
  static thread_local int state = -1;
  static thread_local double thermal_cap = 0.0;
  const auto now = Clock::now();
  if (last_sample == Clock::time_point{} || now - last_sample >= std::chrono::seconds(2)) {
    last_sample = now;
    const int previous = state;
    const double previous_cap = thermal_cap;
    @autoreleasepool {
      state = int(NSProcessInfo.processInfo.thermalState);
    }
    if (state >= int(NSProcessInfoThermalStateCritical)) {
      thermal_cap = 20.0;  // Emergency protection, never override the OS.
      serious_since = {};
      cool_since = {};
    } else if (state >= int(NSProcessInfoThermalStateSerious)) {
      if (serious_since == Clock::time_point{}) serious_since = now;
      // 45/50 FPS cannot divide a 60 Hz FIFO display evenly. Use a
      // sustainable 30 FPS target in serious heat, then recover after cooldown.
      thermal_cap = 30.0;
      cool_since = {};
    } else {
      serious_since = {};
      if (thermal_cap > 0.0) {
        if (cool_since == Clock::time_point{}) cool_since = now;
        if (now - cool_since >= std::chrono::seconds(20)) thermal_cap = 0.0;
      }
    }
    if (state != previous || thermal_cap != previous_cap ||
        last_report == Clock::time_point{} || now - last_report >= std::chrono::seconds(15)) {
      last_report = now;
      const double effective = thermal_cap > 0.0 ?
          (requested > 0.0 ? std::min(requested, thermal_cap) : thermal_cap) : requested;
      REXLOG_INFO("Wolverine thermal: state={} requested_fps={} effective_fps={} thermal_cap={}",
                  state, requested, effective, thermal_cap);
    }
  }
  const double effective = thermal_cap > 0.0 ?
      (requested > 0.0 ? std::min(requested, thermal_cap) : thermal_cap) : requested;
  xowue2ios_loading_end();
  xowue2ios_frame_sample(int(effective), state);
  xowue2ios_display_set_paint_rate(effective);
  return effective;
}

extern "C" const char* xowue2ios_documents_directory() {
  return DocumentsDirectoryCString();
}

std::unique_ptr<rex::ui::WindowedApp> WolverineApp::Create(
    rex::ui::WindowedAppContext& context) {
  return std::unique_ptr<WolverineApp>(
      new WolverineApp(context, "xowue2ios", xowue2ios_PPCImageConfig));
}

void WolverineApp::OnConfigurePaths(rex::PathConfig& paths) {
  InstallWolverineLifecycleObservers();
  g_wolverine_startup_present_effect = rex::cvar::Query<std::string>("present_effect");
  g_wolverine_startup_fsr_limit = rex::cvar::Query<int32_t>("xowue2ios_fsr_output_limit");
  const auto documents = DocumentsDirectory();
  if (documents.empty()) {
    return;
  }

  const auto game_location = ResolveGameLocation(documents);
  const auto game_root = game_location.root;
  const auto user_root = documents / "user";
  const auto container = documents.parent_path();
  // Do not store irreplaceable compiled shaders under Library/Caches:
  // iOS is allowed to purge that directory. Keep the ReXGlue per-title
  // .xsh/.xpso storage in our Files-visible persistent Documents/user folder.
  const auto cache_root = user_root / "shader_cache";
  const auto previous_cache =
      container / "Library" / "Caches" / "XOWUE2iOS";

  std::error_code error;
  std::filesystem::create_directories(documents / "game", error);
  error.clear();
  std::filesystem::create_directories(user_root, error);
  // Move open descriptors within the same volume. Keep the previous game
  // session in Documents until the next launch, even on a launcher failure.
  error.clear();
  diagnostics_directory = user_root / "diagnostics";
  std::filesystem::create_directories(diagnostics_directory, error);
  if (error) diagnostics_directory = documents;
  stderr_location = documents / "XOWUE2iOS-stderr.log";
  if (diagnostics_directory != documents) {
    const auto target = diagnostics_directory / stderr_location.filename();
    error.clear();
    std::filesystem::rename(stderr_location, target, error);
    if (!error) stderr_location = target;
    error.clear();
    std::filesystem::rename(documents / "XOWUE2iOS-Launcher.log",
                            diagnostics_directory / "XOWUE2iOS-Launcher.log", error);
  }
  error.clear();
  std::filesystem::create_directories(cache_root, error);
  PreparePersistentWolverineShaderCache(
      previous_cache, cache_root);
  g_wolverine_data_audit = AuditAndBackupWolverineSaves(documents);

  // Remove only numbered Wolverine log segments from older builds.
  // Preserve all game, save and configuration files.
  error.clear();
  for (std::filesystem::directory_iterator it(documents, error), end;
       !error && it != end; it.increment(error)) {
    const auto filename = it->path().filename().string();
    const std::string prefix = "XOWUE2iOS.";
    const std::string suffix = ".log";
    if (filename.size() <= prefix.size() + suffix.size()) continue;
    std::string folded = filename;
    std::transform(folded.begin(), folded.end(), folded.begin(),
                   [](unsigned char ch) { return char(std::tolower(ch)); });
    if (!folded.starts_with("xowue2ios.") || !folded.ends_with(suffix)) continue;
    const auto digits = filename.substr(prefix.size(), filename.size() - prefix.size() - suffix.size());
    if (!std::all_of(digits.begin(), digits.end(), [](unsigned char ch) {
          return ch >= '0' && ch <= '9';
        })) continue;
    std::error_code remove_error;
    if (it->is_regular_file(remove_error) && !remove_error)
      std::filesystem::remove(it->path(), remove_error);
  }
  // Keep the last play session until the user actually starts another.
  {
    std::ofstream fresh_log(diagnostics_directory / "XOWUE2iOS-Launcher.log",
                            std::ios::out | std::ios::trunc);
    if (!fresh_log) {
      std::fprintf(stderr, "XOWUE2iOS: could not truncate the previous log\n");
    }
  }

  paths.game_data_root = game_root;
  paths.user_data_root = user_root;
  paths.cache_root = cache_root;

  const auto touch_layout_path = user_root / "wolverine_touch_layout_v5.txt";
  error.clear();
  touch_layout_needs_viewport_fit_ =
      !std::filesystem::is_regular_file(touch_layout_path, error) || error;
  rex::input::touch::SetTouchLayoutPath(touch_layout_path.string().c_str());

  // Choose native 720p on a fresh install. Once the app config exists, the
  // resolution selected in Settings is loaded before this hook and is kept.
  error.clear();
  const bool fresh_config = !std::filesystem::exists(paths.config_path, error) || error;
  // A build 75 recovery backup is the one-time migration marker. Keep it
  // intact in diagnostics. Fresh installations no longer generate one.
  auto legacy = paths.config_path;
  legacy += ".pre73.bak";
  const auto backup = diagnostics_directory / "xowue2ios.toml.pre73.bak";
  error.clear();
  const bool initial_upgrade = !std::filesystem::exists(backup, error) && !error &&
      std::filesystem::is_regular_file(legacy, error) && !error;
  if (initial_upgrade && legacy != backup) {
    error.clear();
    std::filesystem::rename(legacy, backup, error);
  }
  const bool legacy_full_hd = REXCVAR_GET(resolution_scale) == 2 &&
      REXCVAR_GET(xowue2ios_scene_percent) == 75 && g_wolverine_startup_present_effect == "fsr";
  if (fresh_config || (initial_upgrade && legacy_full_hd && !error)) {
    REXCVAR_SET(resolution_scale, 1);
    REXCVAR_SET(draw_resolution_scale_x, 1);
    REXCVAR_SET(draw_resolution_scale_y, 1);
    REXCVAR_SET(xowue2ios_scene_percent, 100);
    if (fresh_config) {
      REXCVAR_SET(xowue2ios_guest_fps_cap, 30.0);
      REXCVAR_SET(video_mode_width,1280);
      REXCVAR_SET(video_mode_height,720);
      REXCVAR_SET(touch_opacity, 0.90);
      REXCVAR_SET(xowue2ios_cooperative_wait, false);
      for (auto key : {"xowue2ios_batch_pass_uploads", "vulkan_deferred_resolve_clears",
                       "vulkan_push_constants_descriptors", "vulkan_reuse_transient_texture_descriptors",
                       "vulkan_reuse_unchanged_draw_bindings", "vulkan_skip_inert_no_pixel_draws"})
        rex::cvar::SetFlagByName(key, "false");
    } else {
      rex::cvar::SetFlagByName("xowue2ios_fsr_output_limit", "1080");
      g_wolverine_startup_fsr_limit = 1080;
    }
    rex::ui::SaveSimpleSettingsConfig(paths.config_path);
  }

  REXCVAR_SET(touch_controls, true);

  // Build 34 showed full-screen rainbow texture corruption on Apple A19 Pro.
  // The pinned SDK defaults this experimental direct 32bpp resolve to OFF.
  // Preserve host/FBO rendering, but restore the conservative EDRAM dump +
  // copy-resolve pathway until direct host resolves are verified bit-exact.
  // This changes GPU texture synchronization, NOT native ARM64 AOT execution.
  REXCVAR_SET(direct_host_resolve, false);
  REXCVAR_SET(vulkan_direct_resolve_fast32, false);
  REXCVAR_SET(vulkan_gpu_timestamp_trace_frames, 0);
  rex::cvar::SetFlagByName("show_fps_percentiles", "true");
  // Keep user's CVar settings for Vulkan caches. Live rollback is available
  // in the Video settings instead of forcibly disabling them on startup.

  // The iOS SDK fork supplied a Skate 3 log path in its default argument list.
  // Override it before ReXGlue initializes logging so every session writes a
  // Wolverine-named log in the app's Files-visible Documents folder.
  REXCVAR_SET(log_file, (diagnostics_directory / "XOWUE2iOS-Launcher.log").string());
}

std::optional<rex::PathConfig> WolverineApp::OnFinalizePaths(
    const rex::PathConfig& defaults,
    std::function<void(rex::PathConfig)> resume) {
  RequestSceneOrientation(UIInterfaceOrientationMaskPortrait,
                          [](bool rotated) {
                            REXLOG_INFO(
                                "Wolverine launcher portrait orientation confirmed={}",
                                rotated);
                          });

  // Phone-sized category navigation makes the real resolution, FPS, touch,
  // audio, and exit controls reachable from both the launcher and gameplay.
  REXCVAR_SET(menu_compact, true);
  const double saved_limit = REXCVAR_GET(xowue2ios_guest_fps_cap);
  if (saved_limit != 30. && saved_limit != 60. && saved_limit != 120.)
    REXCVAR_SET(xowue2ios_guest_fps_cap, 30.);
  if (saved_limit == 120. && !HighRefreshAvailable())
    REXCVAR_SET(xowue2ios_guest_fps_cap, 60.);
  if (REXCVAR_GET(resolution_scale)>1 && REXCVAR_GET(xowue2ios_scene_percent)==0)
    REXCVAR_SET(xowue2ios_scene_percent,100);
  PublishEnginePreferences(true);
  NSString* revision = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"LoganRevision"];
  NSString* build = [[NSBundle mainBundle] objectForInfoDictionaryKey:@"CFBundleVersion"];
  REXLOG_INFO("Logan build={} commit={} high_refresh={}", build ? build.UTF8String : "?",
              revision ? revision.UTF8String : "?", HighRefreshAvailable());
  StartWolverineSessionReport(defaults.config_path);
  REXLOG_INFO("Wolverine automatic diagnostics: enabled from launcher; GPU sampling starts with gameplay");
  REXLOG_INFO(
      "Wolverine XAM save audit: writable={} files={} bytes={} backup_created={} note={}",
      g_wolverine_data_audit.user_writable,
      g_wolverine_data_audit.save_files,
      g_wolverine_data_audit.save_bytes,
      g_wolverine_data_audit.backup_created,
      g_wolverine_data_audit.backup_message);
  REXLOG_INFO("Wolverine persistent shader cache: {}",
              (DocumentsDirectory() / "user" / "shader_cache").string());
  auto open_settings = [this] {
    if (!settings_dialog_) return;
    settings_dialog_->Toggle();
    settings_visible_ = settings_dialog_->visible();
  };

  auto start_game =
      [this, resume = std::move(resume)](rex::PathConfig paths) mutable {
        // The SDK uses a non-rotating file descriptor on iOS. POSIX rename
        // keeps that descriptor open, including all startup diagnostics.
        const auto docs = DocumentsDirectory();
        std::error_code rename_error;
        if (!docs.empty()) {
          std::filesystem::rename(diagnostics_directory / "XOWUE2iOS-Launcher.log", docs / "XOWUE2iOS.log", rename_error);
          if (rename_error) REXLOG_WARN("Logan session log rename: {}", rename_error.message());
        }
        PublishEnginePreferences(true);
        g_wolverine_guest_started = true;
        xowue2ios_loading_begin();
        RequestSceneOrientation(
            UIInterfaceOrientationMaskLandscapeLeft,
            [this, resume = std::move(resume), paths = std::move(paths)](
                bool rotated) mutable {
              REXLOG_INFO(
                  "Wolverine game clockwise landscape orientation confirmed={}", rotated);
              xowue2ios_display_start();
              g_wolverine_guest_started = true;
              REXLOG_INFO("Wolverine advanced session: batch_pass_uploads={} MetalFX_probe_status={}",
                  rex::cvar::Query<bool>("xowue2ios_batch_pass_uploads"),
                  xowue2ios_metal_probe_status());
#if XOWUE2IOS_PGO_TRAINING
              static const std::string profile_path =
                  (DocumentsDirectory() / "XOWUE2iOS-%p.profraw").string();
              __llvm_profile_set_filename(profile_path.c_str());
              REXLOG_INFO("Wolverine PGO training active: {}", profile_path);
#endif
              // Prepare phone haptics lazily on the first actual rumble.
              auto* hud = new WolverineTouchHudDialog(
                  imgui_drawer(), touch_layout_needs_viewport_fit_,
                  [this] { return settings_visible_; });
              (void)hud;
              rex::input::touch::SetMenuButtonCallback([this] {
                app_context().CallInUIThreadDeferred([this] {
                  if (rex::input::touch::TouchLayoutEditing()) {
                    rex::input::touch::SetTouchLayoutEditing(false);
                    rex::input::touch::SaveTouchLayout();
                  }
                  if (settings_dialog_) {
                    settings_dialog_->Toggle();
                    settings_visible_ = settings_dialog_->visible();
                  }
                });
              });
              REXLOG_INFO(
                  "Wolverine renderer profile: path={} direct_host_resolve={} direct_resolve_fast32={} gpu_trace_frames={} draw_binding_cache={} transient_descriptor_cache={} inert_skip={} fps_cap={} resolution_scale={} draw_scale_x={} draw_scale_y={}",
                  REXCVAR_GET(render_target_path_vulkan),
                  REXCVAR_GET(direct_host_resolve),
                  REXCVAR_GET(vulkan_direct_resolve_fast32),
                  REXCVAR_GET(vulkan_gpu_timestamp_trace_frames),
                  REXCVAR_GET(vulkan_reuse_unchanged_draw_bindings),
                  REXCVAR_GET(vulkan_reuse_transient_texture_descriptors),
                   REXCVAR_GET(vulkan_skip_inert_no_pixel_draws),
                  REXCVAR_GET(xowue2ios_guest_fps_cap),
                  REXCVAR_GET(resolution_scale),
                  REXCVAR_GET(draw_resolution_scale_x),
                  REXCVAR_GET(draw_resolution_scale_y));
               REXLOG_INFO("Wolverine requested Xbox video={}x{}; draw scale={}x; "
                           "Vulkan descriptor reuse={}, draw reuse={}, inert skip={}",
                           REXCVAR_GET(video_mode_width),
                           REXCVAR_GET(video_mode_height),
                           REXCVAR_GET(resolution_scale),
                           REXCVAR_GET(vulkan_reuse_transient_texture_descriptors),
                           REXCVAR_GET(vulkan_reuse_unchanged_draw_bindings),
                           REXCVAR_GET(vulkan_skip_inert_no_pixel_draws));
              if (resume) {
                resume(std::move(paths));
              }
            });
      };

  // Create the menu after the launcher so it appears above it when opened.
  new WolverineLauncherDialog(imgui_drawer(), defaults, std::move(start_game),
                              open_settings,
                              [this] { return settings_visible_; });
  settings_dialog_ = new WolverineSettingsDialog(
      imgui_drawer(), defaults.config_path,
      [this] { settings_visible_ = false; },
      [this, report_config = defaults.config_path] {
        UpdateWolverineSessionReport(report_config);
        REXLOG_INFO("Wolverine: encerrando a sessão do jogo");
        app_context().QuitFromUIThread();
      });
  return std::nullopt;
}
void WolverineApp::OnShutdown() {
  xowue2ios_display_stop();
#if XOWUE2IOS_PGO_TRAINING
  REXLOG_INFO("Wolverine PGO profile write result={}", __llvm_profile_write_file());
#endif
  xowue2ios_haptics_active(false);
  if (g_wolverine_report_timer) {
    dispatch_source_cancel(g_wolverine_report_timer);
#if !OS_OBJECT_USE_OBJC
    dispatch_release(g_wolverine_report_timer);
#endif
    g_wolverine_report_timer = nullptr;
  }
  rex::input::touch::SetMenuButtonCallback({});
  rex::input::touch::SetTouchLayoutEditing(false);
  rex::input::touch::SetTouchLayoutReservedRect(0.0f, 0.0f, 0.0f, 0.0f);
  settings_dialog_ = nullptr;
  settings_visible_ = false;
}
