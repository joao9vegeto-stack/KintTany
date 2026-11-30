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

REXCVAR_DEFINE_DOUBLE(xowue2ios_guest_fps_cap, 0.0, "XOWUE2iOS",
                      "Maximum guest frame production rate; 0 disables the cap")
    .range(0.0, 120.0)
    .lifecycle(rex::cvar::Lifecycle::kHotReload);

namespace {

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
    WaitForSceneOrientation(window_scene, requested, 50, finish);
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
  std::array<unsigned char, 1024 * 1024> buffer{};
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
            filename != "XOWUE2iOS.log" &&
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
  // Keep shoulders and face buttons anchored to the device edges, like XeniOS.
  // Shrink their art and hit areas to match the 16:9 game viewport on an
  // extra-wide phone, while still allowing the controls to sit in its side bars.
  for (const auto& control : original) {
    rex::input::touch::SetTouchControlPlacement(
        control.id, control.centre_x, control.centre_y,
        control.radius * radius_scale * 1.18f);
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
    if (fit_default_layout_) {
      FitTouchLayoutToGameViewport(io.DisplaySize);
      fit_default_layout_ = false;
    }
    size_t count = 0;
    const auto* controls = rex::input::touch::TouchLayout(&count);
    if (!controls || count == 0) return;
    const float shorter = std::min(io.DisplaySize.x, io.DisplaySize.y);
    const float opacity = std::clamp(float(REXCVAR_GET(touch_opacity)), 0.0f, 1.5f);
    if (opacity <= 0.0f) return;
    const auto state = rex::input::touch::GetTouchVisualState();
    if (!state.active && !state.editing) return;

    ImGui::SetNextWindowPos(ImVec2(0.0f, 0.0f), ImGuiCond_Always);
    ImGui::SetNextWindowSize(io.DisplaySize, ImGuiCond_Always);
    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.0f, 0.0f, 0.0f, 0.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0.0f, 0.0f));
    ImGui::Begin("##wolverine_touch_hud", nullptr,
                 ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                     ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoBackground |
                     ImGuiWindowFlags_NoBringToFrontOnFocus);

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
        const ImVec2 thumb(center.x + x * radius * 0.49f,
                           center.y - y * radius * 0.49f);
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
        const float font_size = std::clamp(radius * 0.63f, 10.0f, 18.0f);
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
        const float half = radius * 0.62f;
        const ImVec2 lo(center.x - half, center.y - half);
        const ImVec2 hi(center.x + half, center.y + half);
        draw->AddRectFilled(lo, hi, fill, half * 0.23f);
        draw->AddRect(lo, hi, HudColor(0.0f, 0.0f, 0.0f, 0.58f),
                      half * 0.23f, 0, line * 2.8f);
        draw->AddRect(lo, hi, outline, half * 0.23f, 0, line * 1.15f);
        const float tip = radius * 0.32f;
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
        draw->AddLine(ImVec2(center.x - radius * 0.23f, center.y - radius * 0.10f),
                      ImVec2(center.x + radius * 0.23f, center.y - radius * 0.10f),
                      ivory, line * 1.5f);
        draw->AddLine(ImVec2(center.x - radius * 0.23f, center.y + radius * 0.10f),
                      ImVec2(center.x + radius * 0.23f, center.y + radius * 0.10f),
                      ivory, line * 1.5f);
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
        const float font_size = std::clamp(radius * 0.80f, 13.0f, 26.0f);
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
                                     std::max(250.0f, shorter * 0.82f));
      const float panel_h = std::clamp(shorter * 0.105f, 48.0f, 76.0f);
      const float panel_x = (io.DisplaySize.x - panel_w) * 0.5f;
      const float panel_y = shorter * 0.16f;
      const float gap = std::max(6.0f, panel_h * 0.08f);
      const float button_w = (panel_w - gap * 4.0f) / 3.0f;
      const ImVec2 panel_min(panel_x, panel_y);
      const ImVec2 panel_max(panel_x + panel_w, panel_y + panel_h);
      draw->AddRectFilled(panel_min, panel_max,
                          HudColor(0.035f, 0.043f, 0.048f, 0.94f), panel_h * 0.22f);
      draw->AddRect(panel_min, panel_max, gold, panel_h * 0.22f, 0, line * 1.25f);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(),
                std::clamp(panel_h * 0.20f, 10.0f, 14.0f),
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
        const float font = action == 1 ? std::clamp(action_h * 0.40f, 11.0f, 16.0f)
                                       : std::clamp(action_h * 0.58f, 14.0f, 22.0f);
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
                          std::function<void()> open_settings)
      : ImGuiDialog(drawer),
        paths_(std::move(paths)),
        resume_(std::move(resume)),
        open_settings_(std::move(open_settings)),
        game_root_(paths_.game_data_root) {}

  bool WantsContinuousRepaint() const override { return true; }

 protected:
  void OnDraw(ImGuiIO& io) override {
    RefreshWhenDue();
    if (io.DisplaySize.x <= 0.0f || io.DisplaySize.y <= 0.0f) {
      return;
    }

    const ImVec2 screen = io.DisplaySize;
    const float shorter = std::min(screen.x, screen.y);
    const float scale = std::clamp(shorter / 402.0f, 0.82f, 1.30f);
    const float margin = std::clamp(shorter * 0.045f, 14.0f, 28.0f);
    const ImVec2 card_min(margin, margin);
    const ImVec2 card_max(screen.x - margin, screen.y - margin);
    const float card_width = card_max.x - card_min.x;
    const float card_height = card_max.y - card_min.y;
    const bool landscape = screen.x > screen.y;

    ImGui::PushStyleColor(ImGuiCol_WindowBg, ImVec4(0.025f, 0.029f, 0.034f, 1.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding, ImVec2(0.0f, 0.0f));
    ImGui::SetNextWindowPos(ImVec2(0.0f, 0.0f), ImGuiCond_Always);
    ImGui::SetNextWindowSize(screen, ImGuiCond_Always);
    ImGui::Begin("##wolverine_launcher", nullptr,
                 ImGuiWindowFlags_NoDecoration | ImGuiWindowFlags_NoMove |
                     ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoBackground);

    ImDrawList* draw = ImGui::GetWindowDrawList();
    const ImU32 background = HudColor(0.025f, 0.030f, 0.034f, 1.0f);
    const ImU32 card = HudColor(0.055f, 0.063f, 0.069f, 1.0f);
    const ImU32 inset = HudColor(0.035f, 0.043f, 0.048f, 1.0f);
    const ImU32 panel = HudColor(0.073f, 0.082f, 0.087f, 1.0f);
    const ImU32 gold = HudColor(0.78f, 0.59f, 0.30f, 1.0f);
    const ImU32 gold_dim = HudColor(0.49f, 0.36f, 0.19f, 1.0f);
    const ImU32 muted = HudColor(0.62f, 0.66f, 0.68f, 1.0f);
    const ImU32 white = HudColor(0.93f, 0.93f, 0.90f, 1.0f);
    const ImU32 border = HudColor(0.25f, 0.28f, 0.29f, 1.0f);
    const bool data_ready = entrypoint_valid_ && entrypoint_matches_build_ && payload_ready_;
    const ImU32 status = data_ready ? HudColor(0.38f, 0.77f, 0.53f, 1.0f)
                         : entrypoint_present_ && entrypoint_valid_ &&
                                   !entrypoint_matches_build_
                             ? HudColor(0.92f, 0.49f, 0.20f, 1.0f)
                             : HudColor(0.81f, 0.34f, 0.22f, 1.0f);

    draw->AddRectFilled(ImVec2(0.0f, 0.0f), screen, background);
    if (landscape) {
      for (int i = 0; i < 6; ++i) {
        const float y = float(i) * screen.y / 6.0f;
        draw->AddRectFilled(ImVec2(0.0f, y),
                            ImVec2(screen.x, y + screen.y / 6.0f),
                            HudColor(0.035f + float(i) * 0.0012f,
                                     0.039f + float(i) * 0.0011f,
                                     0.044f + float(i) * 0.0010f, 1.0f));
      }
    }
    if (landscape) {
      draw->AddRectFilled(card_min, card_max, card, 18.0f * scale);
      draw->AddRect(card_min, card_max, border, 18.0f * scale, 0, 1.0f * scale);
    }

    bool launch_clicked = false;
    bool settings_clicked = false;
    ImVec2 button_min;
    ImVec2 button_size;

    if (landscape) {
      const float left_width = card_width * 0.43f;
      const float split_x = card_min.x + left_width;
      const float pad = 38.0f * scale;
      draw->AddLine(ImVec2(split_x, card_min.y + 28.0f * scale),
                    ImVec2(split_x, card_max.y - 28.0f * scale), border,
                    1.0f * scale);

      DrawClawMark(draw,
                   ImVec2(split_x - 282.0f * scale,
                          card_min.y + 154.0f * scale),
                   210.0f * scale,
                   HudColor(0.72f, 0.43f, 0.19f, 0.13f), 10.0f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 13.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 82.0f * scale), muted,
                "MARVEL  /  2009");
      DrawLabel(draw, imgui_drawer()->ui_font_bold(), 54.0f * scale,
                ImVec2(card_min.x + pad - 2.0f * scale,
                       card_min.y + 125.0f * scale), white, "WOLVERINE");
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 17.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 207.0f * scale), gold,
                "X-MEN ORIGINS");

      const float badge_y = card_min.y + 304.0f * scale;
      const ImVec2 badge_min(card_min.x + pad, badge_y);
      const ImVec2 badge_max(split_x - pad, badge_y + 78.0f * scale);
      draw->AddRectFilled(badge_min, badge_max, inset, 8.0f * scale);
      draw->AddRect(badge_min, badge_max, border, 8.0f * scale, 0,
                    0.8f * scale);
      draw->AddRectFilled(ImVec2(badge_min.x, badge_min.y),
                          ImVec2(badge_min.x + 3.0f * scale, badge_max.y),
                          gold_dim, 1.5f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 12.0f * scale,
                ImVec2(badge_min.x + 18.0f * scale,
                       badge_min.y + 14.0f * scale), gold, "PORT NATIVO iOS");
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(badge_min.x + 18.0f * scale,
                       badge_min.y + 43.0f * scale), white,
                "RECOMPILAÇÃO AOT  /  ARM64");
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(card_min.x + pad, card_max.y - 57.0f * scale), muted,
                "iOS 26  ·  BUILD NATIVO PARA iPHONE");

      const float right_x = split_x + 38.0f * scale;
      const float right_width = card_max.x - right_x - 38.0f * scale;
      const float status_y = card_min.y + 42.0f * scale;
      const ImVec2 status_min(right_x, status_y);
      const ImVec2 status_max(right_x + right_width,
                              status_y + 74.0f * scale);
      draw->AddRectFilled(status_min, status_max, inset, 10.0f * scale);
      draw->AddCircleFilled(ImVec2(right_x + 20.0f * scale,
                                   status_y + 23.0f * scale),
                            4.0f * scale, status, 20);
      const char* headline = !entrypoint_present_ ? "ARQUIVOS DO JOGO NÃO ENCONTRADOS"
                              : !entrypoint_valid_ ? "DEFAULT.XEX INVÁLIDO"
                              : !payload_ready_ ? "DADOS DO JOGO INCOMPLETOS"
                                                : "ARQUIVOS DO JOGO VALIDADOS";
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 13.0f * scale,
                ImVec2(right_x + 34.0f * scale, status_y + 12.0f * scale),
                status, headline);
      const std::string executable_detail = entrypoint_valid_
          ? "default.xex  ·  XEX2"
          : "A entrada do jogo ainda não foi encontrada";
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(right_x + 18.0f * scale, status_y + 43.0f * scale),
                muted, executable_detail.c_str());

      const std::string root_label = RelativeGamePath();
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 11.0f * scale,
                ImVec2(right_x, card_min.y + 162.0f * scale), muted,
                "LOCAL DOS DADOS");
      const ImVec2 path_min(right_x, card_min.y + 184.0f * scale);
      const ImVec2 path_max(right_x + right_width,
                            path_min.y + 68.0f * scale);
      draw->AddRectFilled(path_min, path_max, panel, 8.0f * scale);
      draw->AddRect(path_min, path_max, border, 8.0f * scale, 0,
                    0.8f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font(), 13.0f * scale,
                ImVec2(path_min.x + 17.0f * scale,
                       path_min.y + 24.0f * scale), white, root_label.c_str());

      const float metric_y = card_min.y + 296.0f * scale;
      const float gap = 11.0f * scale;
      const float metric_width = (right_width - 2.0f * gap) / 3.0f;
      const float metric_height = 112.0f * scale;
      const std::string file_count = std::to_string(location_.payload.files);
      const std::string total_size = HumanSize(location_.payload.bytes);
      const std::string update_state = HasXexp() ? "ENCONTRADO" : "OPCIONAL";
      const auto draw_metric = [&](int index, const char* title,
                                   const std::string& value) {
        const float x = right_x + float(index) * (metric_width + gap);
        const ImVec2 lo(x, metric_y);
        const ImVec2 hi(x + metric_width, metric_y + metric_height);
        draw->AddRectFilled(lo, hi, inset, 8.0f * scale);
        draw->AddRect(lo, hi, border, 8.0f * scale, 0, 0.8f * scale);
        DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 10.0f * scale,
                  ImVec2(x + 14.0f * scale, metric_y + 15.0f * scale),
                  muted, title);
        DrawLabel(draw, imgui_drawer()->ui_font_bold(), 21.0f * scale,
                  ImVec2(x + 14.0f * scale, metric_y + 52.0f * scale),
                  white, value.c_str());
      };
      draw_metric(0, "ARQUIVOS", file_count);
      draw_metric(1, "CONTEÚDO", total_size);
      draw_metric(2, "ATUALIZAÇÃO", update_state);

      const float port_y = card_min.y + 470.0f * scale;
      const ImVec2 port_min(right_x, port_y);
      const ImVec2 port_max(right_x + right_width,
                            port_y + 176.0f * scale);
      draw->AddRectFilled(port_min, port_max, inset, 10.0f * scale);
      draw->AddRect(port_min, port_max, border, 10.0f * scale, 0,
                    0.8f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 11.0f * scale,
                ImVec2(port_min.x + 18.0f * scale,
                       port_min.y + 18.0f * scale), gold,
                "PORT NATIVO PARA iOS");
      DrawLabel(draw, imgui_drawer()->ui_font_bold(), 22.0f * scale,
                ImVec2(port_min.x + 18.0f * scale,
                       port_min.y + 49.0f * scale), white,
                "RECOMPILAÇÃO AOT ARM64");
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(port_min.x + 18.0f * scale,
                       port_min.y + 91.0f * scale), muted,
                "XEX2  →  CÓDIGO NATIVO  →  iOS 26");
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(right_x, card_max.y - 59.0f * scale), muted,
                "PASTA CONFERIDA AUTOMATICAMENTE");

      button_size = ImVec2(std::min(right_width, 340.0f * scale),
                           58.0f * scale);
      button_min = ImVec2(card_max.x - 28.0f * scale - button_size.x,
                          card_max.y - button_size.y - 25.0f * scale);
    } else {
      // Compact portrait launcher. The complete information group is centered
      // above the fixed launch action, so it remains legible on tall phones
      // without leaving the game summary crowded into the top edge.
      const float pad = std::clamp(card_width * 0.070f, 22.0f, 30.0f) * scale;
      const float content_w = card_width - 2.0f * pad;
      const float gap = 12.0f * scale;
      const float hero_h = 138.0f * scale;
      const float status_h = 74.0f * scale;
      const float path_h = 64.0f * scale;
      const float metric_h = 82.0f * scale;
      const float content_h = hero_h + status_h + path_h + metric_h + gap * 3.0f;
      const float content_top =
          card_min.y + std::max(26.0f * scale,
                               (card_height - content_h) * 0.43f);
      const float hero_top = content_top;
      const float hero_bottom = hero_top + hero_h;

      draw->AddRectFilledMultiColor(
          ImVec2(card_min.x, hero_top),
          ImVec2(card_max.x, hero_bottom),
          HudColor(0.13f, 0.036f, 0.030f, 1.0f),
          HudColor(0.075f, 0.034f, 0.032f, 1.0f),
          HudColor(0.050f, 0.045f, 0.046f, 1.0f),
          HudColor(0.070f, 0.037f, 0.035f, 1.0f));
      DrawClawMark(draw,
                   ImVec2(card_max.x - pad - 54.0f * scale,
                          hero_top + 22.0f * scale),
                   66.0f * scale, HudColor(0.94f, 0.28f, 0.13f, 0.42f),
                   3.0f * scale);
      draw->AddRectFilled(ImVec2(card_min.x + pad, hero_top + 4.0f * scale),
                          ImVec2(card_min.x + pad + 28.0f * scale,
                                 hero_top + 6.0f * scale),
                          gold, 1.0f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 10.0f * scale,
                ImVec2(card_min.x + pad, hero_top + 18.0f * scale),
                muted, "MARVEL  ·  2009");
      DrawLabel(draw, imgui_drawer()->ui_font_bold(), 43.0f * scale,
                ImVec2(card_min.x + pad - 1.0f * scale,
                       hero_top + 37.0f * scale),
                white, "WOLVERINE");
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 13.0f * scale,
                ImVec2(card_min.x + pad, hero_top + 88.0f * scale),
                gold, "X-MEN ORIGINS");
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(card_min.x + pad, hero_top + 113.0f * scale),
                muted, "PORT iOS NATIVO  ·  RECOMPILAÇÃO AOT ARM64");

      const float status_y = hero_bottom + gap;
      const ImVec2 status_min(card_min.x + pad, status_y);
      const ImVec2 status_max(card_max.x - pad, status_y + status_h);
      draw->AddRectFilled(status_min, status_max, inset, 10.0f * scale);
      draw->AddRect(status_min, status_max, border, 10.0f * scale, 0,
                    0.9f * scale);
      draw->AddRectFilled(ImVec2(status_min.x, status_min.y + 13.0f * scale),
                          ImVec2(status_min.x + 3.0f * scale,
                                 status_max.y - 13.0f * scale),
                          status, 1.5f * scale);
      const char* headline = !entrypoint_present_ ? "ARQUIVOS NÃO ENCONTRADOS"
                              : !entrypoint_valid_ ? "DEFAULT.XEX INVÁLIDO"
                              : !entrypoint_matches_build_
                                  ? "XEX DIFERENTE DESTA IPA"
                              : !payload_ready_ ? "DADOS INCOMPLETOS"
                                                : "JOGO PRONTO PARA INICIAR";
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 11.5f * scale,
                ImVec2(status_min.x + 16.0f * scale,
                       status_min.y + 13.0f * scale),
                status, headline);
      std::string executable_detail;
      if (!entrypoint_present_) {
        executable_detail = "Coloque default.xex na pasta do jogo";
      } else if (!entrypoint_valid_) {
        executable_detail = "O arquivo não tem um cabeçalho XEX2 válido";
      } else if (!entrypoint_matches_build_) {
        executable_detail = "SHA-256 " + AbbreviatedHash(actual_xex_sha256_) +
                            "  ·  esperado " +
                            AbbreviatedHash(ExpectedXexSha256());
      } else {
        executable_detail = "default.xex  ·  XEX2 validado para esta build";
      }
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(status_min.x + 16.0f * scale,
                       status_min.y + 42.0f * scale),
                muted, executable_detail.c_str());

      const float settings_size = 42.0f * scale;
      const ImVec2 settings_min(
          status_max.x - settings_size - 8.0f * scale,
          status_min.y + (status_h - settings_size) * 0.5f);
      ImGui::SetCursorScreenPos(settings_min);
      ImGui::InvisibleButton("##wolverine_launcher_settings",
                             ImVec2(settings_size, settings_size));
      settings_clicked = ImGui::IsItemClicked();
      if (ImGui::IsItemHovered()) ImGui::SetTooltip("Configurações");
      const ImU32 settings_fill =
          ImGui::IsItemActive() ? HudColor(0.34f, 0.13f, 0.08f, 1.0f)
                                : HudColor(0.09f, 0.075f, 0.065f, 1.0f);
      draw->AddRectFilled(settings_min,
                          ImVec2(settings_min.x + settings_size,
                                 settings_min.y + settings_size),
                          settings_fill, settings_size * 0.30f);
      draw->AddRect(settings_min,
                    ImVec2(settings_min.x + settings_size,
                           settings_min.y + settings_size),
                    gold_dim, settings_size * 0.30f, 0, 1.1f * scale);
      const ImVec2 gear_center(settings_min.x + settings_size * 0.5f,
                               settings_min.y + settings_size * 0.5f);
      const float gear_radius = 8.0f * scale;
      draw->AddCircle(gear_center, gear_radius, gold, 24, 1.8f * scale);
      draw->AddCircleFilled(gear_center, 2.2f * scale, gold, 16);
      for (int tooth = 0; tooth < 8; ++tooth) {
        const float angle = float(tooth) * 0.78539816339f;
        draw->AddLine(
            ImVec2(gear_center.x + std::cos(angle) * gear_radius * 1.16f,
                   gear_center.y + std::sin(angle) * gear_radius * 1.16f),
            ImVec2(gear_center.x + std::cos(angle) * gear_radius * 1.52f,
                   gear_center.y + std::sin(angle) * gear_radius * 1.52f),
            gold, 1.8f * scale);
      }

      const float path_y = status_max.y + gap;
      const ImVec2 path_min(card_min.x + pad, path_y);
      const ImVec2 path_max(card_max.x - pad, path_y + path_h);
      draw->AddRectFilled(path_min, path_max, panel, 9.0f * scale);
      draw->AddRect(path_min, path_max, border, 9.0f * scale, 0,
                    0.9f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 9.5f * scale,
                ImVec2(path_min.x + 14.0f * scale,
                       path_min.y + 9.0f * scale),
                muted, "PASTA DO JOGO");
      const std::string root_label = RelativeGamePath();
      draw->PushClipRect(ImVec2(path_min.x + 12.0f * scale,
                                path_min.y + 31.0f * scale),
                         ImVec2(path_max.x - 10.0f * scale,
                                path_max.y - 4.0f * scale), true);
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(path_min.x + 14.0f * scale,
                       path_min.y + 34.0f * scale),
                white, root_label.c_str());
      draw->PopClipRect();

      const float metric_y = path_max.y + gap;
      const float metric_gap = 8.0f * scale;
      const float metric_width = (content_w - 2.0f * metric_gap) / 3.0f;
      const std::string file_count = std::to_string(location_.payload.files);
      const std::string total_size = HumanSize(location_.payload.bytes);
      const std::string update_state = HasXexp() ? "UPDATE" : "BASE";
      const auto draw_metric = [&](int index, const char* title,
                                   const std::string& value) {
        const float x = card_min.x + pad + float(index) * (metric_width + metric_gap);
        const ImVec2 lo(x, metric_y);
        const ImVec2 hi(x + metric_width, metric_y + metric_h);
        draw->AddRectFilled(lo, hi, inset, 8.0f * scale);
        draw->AddRect(lo, hi, border, 8.0f * scale, 0, 0.9f * scale);
        DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 9.0f * scale,
                  ImVec2(x + 10.0f * scale, metric_y + 12.0f * scale),
                  muted, title);
        DrawLabel(draw, imgui_drawer()->ui_font_bold(), 16.0f * scale,
                  ImVec2(x + 10.0f * scale, metric_y + 45.0f * scale),
                  white, value.c_str());
      };
      draw_metric(0, "ARQUIVOS", file_count);
      draw_metric(1, "TAMANHO", total_size);
      draw_metric(2, "UPDATE", update_state);

      button_size = ImVec2(content_w, 60.0f * scale);
      button_min = ImVec2(card_min.x + pad,
                          card_max.y - button_size.y - 22.0f * scale);

      static const std::string build_number = [] {
        NSString* version =
            [[NSBundle mainBundle] objectForInfoDictionaryKey:@"CFBundleVersion"];
        const char* utf8 = version ? [version UTF8String] : nullptr;
        return std::string(utf8 ? utf8 : "LOCAL");
      }();
      const std::string build_footer =
          std::string("NATIVO PARA iOS  ·  BUILD ") + build_number;
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 9.0f * scale,
                ImVec2(card_min.x + pad, button_min.y - 20.0f * scale),
                muted, build_footer.c_str());
    }
    ImGui::SetCursorScreenPos(button_min);
    ImGui::InvisibleButton("##wolverine_launch_button", button_size);
    launch_clicked = ImGui::IsItemClicked() && data_ready;
    const bool hovered = ImGui::IsItemHovered();
    const bool active = ImGui::IsItemActive();
    const ImU32 button_color = !data_ready
                                   ? HudColor(0.14f, 0.16f, 0.16f, 1.0f)
                               : active ? HudColor(0.62f, 0.17f, 0.09f, 1.0f)
                               : hovered ? HudColor(1.00f, 0.43f, 0.20f, 1.0f)
                                         : HudColor(0.91f, 0.30f, 0.12f, 1.0f);
    draw->AddRectFilled(button_min,
                        ImVec2(button_min.x + button_size.x,
                               button_min.y + button_size.y),
                        button_color, 9.0f * scale);
    draw->AddRect(button_min,
                  ImVec2(button_min.x + button_size.x,
                         button_min.y + button_size.y),
                  HudColor(1.00f, 0.62f, 0.42f, data_ready ? 0.55f : 0.14f),
                  9.0f * scale);
    const char* button_label = !entrypoint_valid_ ? "AGUARDANDO ARQUIVOS"
                               : !entrypoint_matches_build_ ? "XEX NÃO COMPATÍVEL"
                               : !payload_ready_ ? "DADOS INCOMPLETOS"
                                                 : "INICIAR O JOGO";
    const float label_size = 16.0f * scale;
    const ImVec2 label_extent = imgui_drawer()->ui_font_bold()->CalcTextSizeA(
        label_size, FLT_MAX, button_size.x - 20.0f * scale, button_label);
    draw->AddText(imgui_drawer()->ui_font_bold(), label_size,
                  ImVec2(button_min.x + (button_size.x - label_extent.x) * 0.5f,
                         button_min.y + (button_size.y - label_extent.y) * 0.5f),
                  data_ready ? HudColor(0.08f, 0.07f, 0.06f, 1.0f) : muted,
                  button_label);

    if (!launch_error_.empty()) {
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(button_min.x, button_min.y - 20.0f * scale),
                HudColor(0.92f, 0.42f, 0.29f, 1.0f), launch_error_.c_str());
    }

    ImGui::End();
    ImGui::PopStyleVar();
    ImGui::PopStyleColor();

    if (settings_clicked && open_settings_) {
      open_settings_();
      return;
    }

    if (launch_clicked) {
      Refresh(true);
      launch_error_.clear();
      if (!entrypoint_valid_ || !entrypoint_matches_build_ || !payload_ready_) {
        launch_error_ = entrypoint_valid_ && !entrypoint_matches_build_
                            ? "default.xex não corresponde ao código ARM64 desta IPA."
                            : "A pasta detectada ainda não contém os dados do jogo.";
        return;
      }
      if (!PrepareEntrypointAtRoot(location_, &launch_error_)) {
        return;
      }
      paths_.game_data_root = location_.root;
      REXLOG_INFO("Wolverine data-root preflight: root={}, entrypoint={}, xex_sha256={}, build_xex_sha256={}, payload_files={}, payload_bytes={}, default.xexp={}",
                  location_.root.string(), location_.entrypoint.string(),
                  actual_xex_sha256_, ExpectedXexSha256(),
                  location_.payload.files, location_.payload.bytes,
                  std::filesystem::is_regular_file(location_.root / "default.xexp"));
      auto resume = std::move(resume_);
      auto paths = std::move(paths_);
      Close();
      if (resume) {
        resume(std::move(paths));
      }
    }
  }

 private:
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
        now - last_scan_ >= std::chrono::seconds(3)) {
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

extern "C" const char* xowue2ios_documents_directory() {
  return DocumentsDirectoryCString();
}

std::unique_ptr<rex::ui::WindowedApp> WolverineApp::Create(
    rex::ui::WindowedAppContext& context) {
  return std::unique_ptr<WolverineApp>(
      new WolverineApp(context, "xowue2ios", xowue2ios_PPCImageConfig));
}

void WolverineApp::OnConfigurePaths(rex::PathConfig& paths) {
  const auto documents = DocumentsDirectory();
  if (documents.empty()) {
    return;
  }

  const auto game_location = ResolveGameLocation(documents);
  const auto game_root = game_location.root;
  const auto user_root = documents / "user";
  const auto container = documents.parent_path();
  const auto cache_root =
      container / "Library" / "Caches" / "XOWUE2iOS";

  std::error_code error;
  std::filesystem::create_directories(documents / "game", error);
  error.clear();
  std::filesystem::create_directories(user_root, error);
  error.clear();
  std::filesystem::create_directories(cache_root, error);

  // Start each run with a fresh log. The rotating sink used by ReXGlue opens
  // an explicit log_file path in append mode, so it would otherwise retain
  // every earlier launch in the same file.
  {
    std::ofstream fresh_log(documents / "XOWUE2iOS.log",
                            std::ios::out | std::ios::trunc);
    if (!fresh_log) {
      std::fprintf(stderr, "XOWUE2iOS: could not truncate the previous log\n");
    }
  }

  paths.game_data_root = game_root;
  paths.user_data_root = user_root;
  paths.cache_root = cache_root;

  const auto touch_layout_path = user_root / "wolverine_touch_layout_v3.txt";
  error.clear();
  touch_layout_needs_viewport_fit_ =
      !std::filesystem::is_regular_file(touch_layout_path, error) || error;
  rex::input::touch::SetTouchLayoutPath(touch_layout_path.string().c_str());

  // Choose native 720p on a fresh install. Once the app config exists, the
  // resolution selected in Settings is loaded before this hook and is kept.
  error.clear();
  const bool fresh_config = !std::filesystem::exists(paths.config_path, error) || error;
  if (fresh_config) {
    REXCVAR_SET(resolution_scale, 1);
    REXCVAR_SET(draw_resolution_scale_x, 1);
    REXCVAR_SET(draw_resolution_scale_y, 1);
    REXCVAR_SET(touch_opacity, 0.90);
  }

  REXCVAR_SET(touch_controls, true);

  // Restore the renderer path from the last run that advanced through 7,119
  // swaps. Keep the first eight frame summaries for a direct regression check.
  // The separately confirmed vector-pack alias bug is patched in codegen.
  REXCVAR_SET(vulkan_direct_resolve_fast32, true);
  REXCVAR_SET(vulkan_gpu_timestamp_trace_frames, 8);
  REXCVAR_SET(vulkan_reuse_unchanged_draw_bindings, false);
  REXCVAR_SET(vulkan_reuse_transient_texture_descriptors, false);

  // The iOS SDK fork supplied a Skate 3 log path in its default argument list.
  // Override it before ReXGlue initializes logging so every session writes a
  // Wolverine-named log in the app's Files-visible Documents folder.
  REXCVAR_SET(log_file, (documents / "XOWUE2iOS.log").string());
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
  auto open_settings = [this] {
    if (!settings_dialog_) return;
    settings_dialog_->Toggle();
    settings_visible_ = settings_dialog_->visible();
  };

  auto start_game =
      [this, resume = std::move(resume)](rex::PathConfig paths) mutable {
        RequestSceneOrientation(
            UIInterfaceOrientationMaskLandscape,
            [this, resume = std::move(resume), paths = std::move(paths)](
                bool rotated) mutable {
              REXLOG_INFO(
                  "Wolverine game landscape orientation confirmed={}", rotated);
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
                  "Wolverine renderer profile: direct_resolve_fast32={} gpu_trace_frames={} draw_binding_cache={} transient_descriptor_cache={} fps_cap={} resolution_scale={} draw_scale_x={} draw_scale_y={}",
                  REXCVAR_GET(vulkan_direct_resolve_fast32),
                  REXCVAR_GET(vulkan_gpu_timestamp_trace_frames),
                  REXCVAR_GET(vulkan_reuse_unchanged_draw_bindings),
                  REXCVAR_GET(vulkan_reuse_transient_texture_descriptors),
                  REXCVAR_GET(xowue2ios_guest_fps_cap),
                  REXCVAR_GET(resolution_scale),
                  REXCVAR_GET(draw_resolution_scale_x),
                  REXCVAR_GET(draw_resolution_scale_y));
              if (resume) {
                resume(std::move(paths));
              }
            });
      };

  // Create the menu after the launcher so it appears above it when opened.
  new WolverineLauncherDialog(imgui_drawer(), defaults, std::move(start_game),
                              open_settings);
  settings_dialog_ = new rex::ui::SimpleSettingsDialog(
      imgui_drawer(), defaults.config_path,
      [] { return rex::ui::SimpleProfileState{}; },
      [](int, std::string, bool) {},
      [this] { settings_visible_ = false; },
      [this] {
        REXLOG_INFO("Wolverine: encerrando a sessão do jogo");
        app_context().QuitFromUIThread();
      },
      [this] {
        REXLOG_INFO("Wolverine: encerrando o app para aplicar ajustes");
        app_context().QuitFromUIThread();
      });
  settings_dialog_->SetTouchLayoutCallbacks(
      [](bool editing) {
        rex::input::touch::SetTouchLayoutEditing(editing);
      },
      [] {
        rex::input::touch::ResetTouchLayout();
        FitTouchLayoutToGameViewport(ImGui::GetIO().DisplaySize);
      });
  return std::nullopt;
}
void WolverineApp::OnShutdown() {
  rex::input::touch::SetMenuButtonCallback({});
  rex::input::touch::SetTouchLayoutEditing(false);
  rex::input::touch::SetTouchLayoutReservedRect(0.0f, 0.0f, 0.0f, 0.0f);
  settings_dialog_ = nullptr;
  settings_visible_ = false;
}
