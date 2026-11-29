#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <Foundation/Foundation.h>
#include <imgui.h>
#include <rex/cvar.h>
#include <rex/input/touch_input_driver.h>
#include <rex/logging.h>
#include <rex/ui/imgui_dialog.h>
#include <rex/ui/imgui_drawer.h>

#include <array>
#include <algorithm>
#include <cmath>
#include <cfloat>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <functional>
#include <string>
#include <system_error>
#include <utility>
#include <vector>

// These settings are defined by the SDK touch driver and accessed here by
// their exported storage accessors.
REXCVAR_DECLARE(bool, touch_controls);
REXCVAR_DECLARE(double, touch_opacity);

namespace {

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

class WolverineTouchHudDialog final : public rex::ui::ImGuiDialog {
 public:
  explicit WolverineTouchHudDialog(rex::ui::ImGuiDrawer* drawer)
      : ImGuiDialog(drawer) {}

  bool WantsContinuousRepaint() const override { return true; }

 protected:
  void OnDraw(ImGuiIO& io) override {
    if (io.DisplaySize.x <= 0.0f || io.DisplaySize.y <= 0.0f ||
        !REXCVAR_GET(touch_controls)) {
      return;
    }

    size_t count = 0;
    const auto* controls = rex::input::touch::TouchLayout(&count);
    if (!controls || count == 0) {
      return;
    }
    const auto state = rex::input::touch::GetTouchVisualState();
    const float shorter = std::min(io.DisplaySize.x, io.DisplaySize.y);
    const float scale = std::clamp(shorter / 390.0f, 0.72f, 1.25f);
    const float opacity = std::clamp(float(REXCVAR_GET(touch_opacity)), 0.0f, 2.0f);
    if (opacity <= 0.0f) {
      return;
    }

    ImDrawList* draw = ImGui::GetForegroundDrawList();
    const float line = std::max(1.35f, shorter * 0.0025f);
    const ImU32 ivory = HudColor(0.93f, 0.93f, 0.89f,
                                  std::clamp(0.78f * opacity, 0.0f, 0.95f));
    const ImU32 amber = HudColor(0.96f, 0.57f, 0.12f,
                                  std::clamp(0.72f * opacity, 0.0f, 0.88f));
    const ImU32 idle = HudColor(0.025f, 0.032f, 0.041f,
                                 std::clamp(0.24f * opacity, 0.0f, 0.47f));
    const ImU32 pressed_fill = HudColor(0.73f, 0.24f, 0.09f,
                                        std::clamp(0.74f * opacity, 0.0f, 0.92f));

    for (size_t i = 0; i < count; ++i) {
      const auto& control = controls[i];
      const float radius = control.radius * shorter;
      const ImVec2 center(control.centre_x * io.DisplaySize.x,
                          control.centre_y * io.DisplaySize.y);
      const size_t id = size_t(control.id);
      const bool pressed = state.active && id < state.pressed.size() &&
                           state.pressed[id];
      const ImU32 accent = pressed ? ivory : amber;
      const ImU32 fill = pressed ? pressed_fill : idle;

      if (control.is_stick) {
        draw->AddCircleFilled(center, radius, fill, 48);
        draw->AddCircle(center, radius, accent, 48, line);
        draw->AddCircle(center, radius * 0.62f,
                        HudColor(0.82f, 0.83f, 0.82f,
                                 std::clamp(0.16f * opacity, 0.0f, 0.25f)),
                        36, line * 0.75f);
        const float x = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_x : state.right_x;
        const float y = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_y : state.right_y;
        const ImVec2 thumb(center.x + x * radius * 0.57f,
                           center.y - y * radius * 0.57f);
        const float thumb_radius = radius * 0.31f;
        draw->AddCircleFilled(thumb, thumb_radius,
                              HudColor(0.12f, 0.14f, 0.16f,
                                       std::clamp(0.46f * opacity, 0.0f, 0.70f)),
                              36);
        draw->AddCircle(thumb, thumb_radius, accent, 36, line * 0.9f);
        draw->AddLine(ImVec2(thumb.x - thumb_radius * 0.37f, thumb.y),
                      ImVec2(thumb.x + thumb_radius * 0.37f, thumb.y), accent,
                      line * 0.75f);
        draw->AddLine(ImVec2(thumb.x, thumb.y - thumb_radius * 0.37f),
                      ImVec2(thumb.x, thumb.y + thumb_radius * 0.37f), accent,
                      line * 0.75f);
        continue;
      }

      const char* label = control.label ? control.label : "";
      const bool shoulder =
          control.id == rex::input::touch::TouchControlId::kLeftShoulder ||
          control.id == rex::input::touch::TouchControlId::kRightShoulder ||
          control.id == rex::input::touch::TouchControlId::kLeftTrigger ||
          control.id == rex::input::touch::TouchControlId::kRightTrigger;
      if (shoulder) {
        const ImVec2 half(radius * 1.52f, radius * 0.72f);
        draw->AddRectFilled(ImVec2(center.x - half.x, center.y - half.y),
                            ImVec2(center.x + half.x, center.y + half.y), fill,
                            half.y);
        draw->AddRect(ImVec2(center.x - half.x, center.y - half.y),
                      ImVec2(center.x + half.x, center.y + half.y), accent,
                      half.y);
        const float font_size = std::clamp(radius * 0.62f, 10.0f, 19.0f);
        const ImVec2 text_size = imgui_drawer()->ui_font_semibold()->CalcTextSizeA(
            font_size, FLT_MAX, 0.0f, label);
        draw->AddText(imgui_drawer()->ui_font_semibold(), font_size,
                      ImVec2(center.x - text_size.x * 0.5f,
                             center.y - text_size.y * 0.5f),
                      ivory, label);
        continue;
      }

      draw->AddCircleFilled(center, radius, fill, 36);
      draw->AddCircle(center, radius, accent, 36, line);
      if (control.glyph == rex::input::touch::TouchGlyph::kUp ||
          control.glyph == rex::input::touch::TouchGlyph::kDown ||
          control.glyph == rex::input::touch::TouchGlyph::kLeft ||
          control.glyph == rex::input::touch::TouchGlyph::kRight) {
        const float half = radius * 0.34f;
        ImVec2 a(center.x, center.y - half);
        ImVec2 b(center.x - half, center.y + half);
        ImVec2 c(center.x + half, center.y + half);
        if (control.glyph == rex::input::touch::TouchGlyph::kDown) {
          a.y = center.y + half; b.y = center.y - half; c.y = center.y - half;
        } else if (control.glyph == rex::input::touch::TouchGlyph::kLeft) {
          a = ImVec2(center.x - half, center.y);
          b = ImVec2(center.x + half, center.y - half);
          c = ImVec2(center.x + half, center.y + half);
        } else if (control.glyph == rex::input::touch::TouchGlyph::kRight) {
          a = ImVec2(center.x + half, center.y);
          b = ImVec2(center.x - half, center.y - half);
          c = ImVec2(center.x - half, center.y + half);
        }
        draw->AddTriangleFilled(a, b, c, ivory);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kBack) {
        draw->AddLine(ImVec2(center.x + radius * 0.22f, center.y - radius * 0.32f),
                      ImVec2(center.x - radius * 0.18f, center.y), ivory, line * 1.5f);
        draw->AddLine(ImVec2(center.x - radius * 0.18f, center.y),
                      ImVec2(center.x + radius * 0.22f, center.y + radius * 0.32f), ivory, line * 1.5f);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kStart) {
        draw->AddLine(ImVec2(center.x - radius * 0.30f, center.y - radius * 0.12f),
                      ImVec2(center.x + radius * 0.30f, center.y - radius * 0.12f), ivory, line * 1.5f);
        draw->AddLine(ImVec2(center.x - radius * 0.30f, center.y + radius * 0.12f),
                      ImVec2(center.x + radius * 0.30f, center.y + radius * 0.12f), ivory, line * 1.5f);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kMenu) {
        draw->AddCircle(center, radius * 0.28f, ivory, 24, line * 1.2f);
        for (int tooth = 0; tooth < 8; ++tooth) {
          const float angle = float(tooth) * 0.78539816339f;
          const ImVec2 a(center.x + std::cos(angle) * radius * 0.36f,
                         center.y + std::sin(angle) * radius * 0.36f);
          const ImVec2 b(center.x + std::cos(angle) * radius * 0.55f,
                         center.y + std::sin(angle) * radius * 0.55f);
          draw->AddLine(a, b, ivory, line * 1.2f);
        }
      } else if (*label) {
        const float font_size = std::clamp(radius * 0.72f, 13.0f, 28.0f);
        const ImVec2 text_size = imgui_drawer()->ui_font_bold()->CalcTextSizeA(
            font_size, FLT_MAX, 0.0f, label);
        draw->AddText(imgui_drawer()->ui_font_bold(), font_size,
                      ImVec2(center.x - text_size.x * 0.5f,
                             center.y - text_size.y * 0.5f),
                      ivory, label);
      }
    }
  }
};

class WolverineLauncherDialog final : public rex::ui::ImGuiDialog {
 public:
  WolverineLauncherDialog(rex::ui::ImGuiDrawer* drawer,
                          rex::PathConfig paths,
                          std::function<void(rex::PathConfig)> resume)
      : ImGuiDialog(drawer),
        paths_(std::move(paths)),
        resume_(std::move(resume)),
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
    const ImU32 background = HudColor(0.025f, 0.029f, 0.034f, 1.0f);
    const ImU32 card = HudColor(0.055f, 0.062f, 0.068f, 1.0f);
    const ImU32 inset = HudColor(0.034f, 0.039f, 0.044f, 1.0f);
    const ImU32 amber = HudColor(0.94f, 0.49f, 0.12f, 1.0f);
    const ImU32 muted = HudColor(0.57f, 0.61f, 0.65f, 1.0f);
    const ImU32 white = HudColor(0.91f, 0.91f, 0.88f, 1.0f);
    const ImU32 border = HudColor(0.25f, 0.27f, 0.28f, 1.0f);
    const bool data_ready = entrypoint_valid_ && payload_ready_;
    const ImU32 status = data_ready ? HudColor(0.38f, 0.77f, 0.53f, 1.0f)
                                    : HudColor(0.81f, 0.34f, 0.22f, 1.0f);

    draw->AddRectFilled(ImVec2(0.0f, 0.0f), screen, background);
    for (int i = 0; i < 6; ++i) {
      const float y = float(i) * screen.y / 6.0f;
      draw->AddRectFilled(ImVec2(0.0f, y), ImVec2(screen.x, y + screen.y / 6.0f),
                          HudColor(0.035f + float(i) * 0.0012f,
                                   0.039f + float(i) * 0.0011f,
                                   0.044f + float(i) * 0.0010f, 1.0f));
    }
    draw->AddRectFilled(card_min, card_max, card, 22.0f * scale);
    draw->AddRect(card_min, card_max, border, 22.0f * scale);
    draw->AddRectFilled(ImVec2(card_min.x, card_min.y + 22.0f * scale),
                        ImVec2(card_min.x + 4.0f * scale, card_max.y - 22.0f * scale),
                        amber, 2.0f * scale);

    bool launch_clicked = false;
    ImVec2 button_min;
    ImVec2 button_size;

    if (landscape) {
      const float left_width = card_width * 0.41f;
      const float split_x = card_min.x + left_width;
      const float pad = 30.0f * scale;
      DrawClawMark(draw, ImVec2(card_min.x + pad, card_min.y + 35.0f * scale),
                   44.0f * scale, amber, 4.2f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 13.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 104.0f * scale), muted,
                "MARVEL  /  2009");
      DrawLabel(draw, imgui_drawer()->ui_font_bold(), 38.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 137.0f * scale), white,
                "WOLVERINE");
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 15.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 187.0f * scale), amber,
                "X-MEN ORIGINS");
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(card_min.x + pad, card_max.y - 44.0f * scale), muted,
                "IOS 26  /  XBOX 360 EMULATION");
      draw->AddLine(ImVec2(split_x, card_min.y + 26.0f * scale),
                    ImVec2(split_x, card_max.y - 26.0f * scale), border,
                    1.0f * scale);
      DrawClawMark(draw, ImVec2(card_max.x - 84.0f * scale, card_min.y + 23.0f * scale),
                   42.0f * scale, HudColor(0.39f, 0.18f, 0.13f, 0.68f),
                   3.2f * scale);

      const float right_x = split_x + pad;
      const float right_width = card_max.x - pad - right_x;
      const float status_y = card_min.y + 31.0f * scale;
      draw->AddRectFilled(ImVec2(right_x, status_y),
                          ImVec2(right_x + right_width, status_y + 74.0f * scale),
                          inset, 11.0f * scale);
      draw->AddCircleFilled(ImVec2(right_x + 19.0f * scale,
                                   status_y + 22.0f * scale),
                            4.0f * scale, status, 20);
      const char* headline = !entrypoint_present_ ? "ARQUIVOS DO JOGO NÃO ENCONTRADOS"
                              : !entrypoint_valid_ ? "DEFAULT.XEX INVÁLIDO"
                              : !payload_ready_ ? "SÓ O EXECUTÁVEL FOI ENCONTRADO"
                                                : "JOGO PRONTO PARA INICIAR";
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 13.0f * scale,
                ImVec2(right_x + 32.0f * scale, status_y + 12.0f * scale), status,
                headline);
      const std::string details = entrypoint_valid_
          ? "default.xex  /  XEX2 validado"
          : "Copie o jogo extraído para a pasta game";
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(right_x + 18.0f * scale, status_y + 42.0f * scale), muted,
                details.c_str());

      const std::string root_label = RelativeGamePath();
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 11.0f * scale,
                ImVec2(right_x, status_y + 91.0f * scale), muted,
                "PASTA DE DADOS");
      DrawLabel(draw, imgui_drawer()->ui_font(), 13.0f * scale,
                ImVec2(right_x, status_y + 111.0f * scale), white,
                root_label.c_str());
      const std::string payload_label =
          std::to_string(location_.payload.files) + " arquivos  /  " +
          HumanSize(location_.payload.bytes);
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(right_x, status_y + 135.0f * scale), muted,
                payload_label.c_str());
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(right_x, status_y + 158.0f * scale), muted,
                "A pasta é verificada automaticamente.");
      const std::string xexp_label = HasXexp()
          ? "DEFAULT.XEXP DETECTADO"
          : "SEM DEFAULT.XEXP  /  UPDATE OPCIONAL";
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(right_x, status_y + 178.0f * scale), muted,
                xexp_label.c_str());

      button_size = ImVec2(right_width, 60.0f * scale);
      button_min = ImVec2(right_x, card_max.y - button_size.y - 27.0f * scale);
    } else {
      const float pad = 25.0f * scale;
      DrawClawMark(draw, ImVec2(card_min.x + pad, card_min.y + 29.0f * scale),
                   42.0f * scale, amber, 4.0f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 12.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 91.0f * scale), muted,
                "MARVEL  /  X-MEN ORIGINS  /  2009");
      DrawLabel(draw, imgui_drawer()->ui_font_bold(), 38.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 119.0f * scale), white,
                "WOLVERINE");
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 14.0f * scale,
                ImVec2(card_min.x + pad, card_min.y + 169.0f * scale), amber,
                "XOWUE2iOS  ·  IOS 26");
      DrawClawMark(draw, ImVec2(card_max.x - 90.0f * scale, card_min.y + 44.0f * scale),
                   48.0f * scale, HudColor(0.39f, 0.18f, 0.13f, 0.7f),
                   3.6f * scale);

      const float info_y = card_min.y + 218.0f * scale;
      const float info_h = std::min(166.0f * scale, card_height * 0.24f);
      draw->AddRectFilled(ImVec2(card_min.x + pad, info_y),
                          ImVec2(card_max.x - pad, info_y + info_h), inset,
                          12.0f * scale);
      draw->AddCircleFilled(ImVec2(card_min.x + pad + 15.0f * scale,
                                   info_y + 20.0f * scale),
                            4.0f * scale, status, 20);
      const char* headline = !entrypoint_present_ ? "ARQUIVOS NÃO ENCONTRADOS"
                              : !entrypoint_valid_ ? "DEFAULT.XEX INVÁLIDO"
                              : !payload_ready_ ? "DADOS DO JOGO INCOMPLETOS"
                                                : "JOGO PRONTO PARA INICIAR";
      DrawLabel(draw, imgui_drawer()->ui_font_semibold(), 12.0f * scale,
                ImVec2(card_min.x + pad + 27.0f * scale,
                       info_y + 11.0f * scale), status, headline);
      const std::string payload_label =
          std::to_string(location_.payload.files) + " arquivos  /  " +
          HumanSize(location_.payload.bytes);
      DrawLabel(draw, imgui_drawer()->ui_font(), 12.0f * scale,
                ImVec2(card_min.x + pad + 15.0f * scale,
                       info_y + 42.0f * scale), white, payload_label.c_str());
      const std::string root_label = RelativeGamePath();
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(card_min.x + pad + 15.0f * scale,
                       info_y + 66.0f * scale), muted, root_label.c_str());
      DrawLabel(draw, imgui_drawer()->ui_font(), 11.0f * scale,
                ImVec2(card_min.x + pad + 15.0f * scale,
                       info_y + 88.0f * scale), muted,
                entrypoint_valid_ ? "default.xex / XEX2 validado"
                                  : "Extraia os arquivos do jogo para game/");
      const std::string xexp_label = HasXexp()
          ? "default.xexp detectado"
          : "default.xexp ausente (update opcional)";
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(card_min.x + pad + 15.0f * scale,
                       info_y + 112.0f * scale), muted, xexp_label.c_str());

      button_size = ImVec2(card_width - 2.0f * pad, 62.0f * scale);
      button_min = ImVec2(card_min.x + pad,
                          card_max.y - button_size.y - 34.0f * scale);
      DrawLabel(draw, imgui_drawer()->ui_font(), 10.0f * scale,
                ImVec2(button_min.x, button_min.y - 22.0f * scale), muted,
                "DESTINO AUTOMÁTICO  /  ARQUIVOS > XOWUE2iOS > game");
    }

    ImGui::SetCursorScreenPos(button_min);
    ImGui::InvisibleButton("##wolverine_launch_button", button_size);
    launch_clicked = ImGui::IsItemClicked() && data_ready;
    const bool hovered = ImGui::IsItemHovered();
    const bool active = ImGui::IsItemActive();
    const ImU32 button_color = !data_ready
                                   ? HudColor(0.14f, 0.15f, 0.15f, 1.0f)
                               : active ? HudColor(0.70f, 0.27f, 0.10f, 1.0f)
                               : hovered ? HudColor(1.0f, 0.58f, 0.17f, 1.0f)
                                         : amber;
    draw->AddRectFilled(button_min,
                        ImVec2(button_min.x + button_size.x,
                               button_min.y + button_size.y),
                        button_color, 9.0f * scale);
    draw->AddRect(button_min,
                  ImVec2(button_min.x + button_size.x,
                         button_min.y + button_size.y),
                  HudColor(1.0f, 0.73f, 0.34f, data_ready ? 0.75f : 0.14f),
                  9.0f * scale);
    const char* button_label = !entrypoint_valid_ ? "AGUARDANDO JOGO"
                               : !payload_ready_ ? "COPIE OS DADOS DO JOGO"
                                                 : "INICIAR WOLVERINE";
    const float label_size = 18.0f * scale;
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

    if (launch_clicked) {
      Refresh();
      launch_error_.clear();
      if (!entrypoint_valid_ || !payload_ready_) {
        launch_error_ = "A pasta detectada ainda não contém os dados do jogo.";
        return;
      }
      if (!PrepareEntrypointAtRoot(location_, &launch_error_)) {
        return;
      }
      paths_.game_data_root = location_.root;
      REXLOG_INFO("Wolverine data-root preflight: root={}, entrypoint={}, payload_files={}, payload_bytes={}, default.xexp={}",
                  location_.root.string(), location_.entrypoint.string(),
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

  void Refresh() {
    const auto previous_root = game_root_;
    const auto previous_entrypoint = location_.entrypoint;
    const auto previous_payload_files = location_.payload.files;
    const auto previous_payload_bytes = location_.payload.bytes;
    const bool was_present = entrypoint_present_;
    const bool was_valid = entrypoint_valid_;
    const bool was_ready = payload_ready_;
    const auto documents = DocumentsDirectory();
    if (!documents.empty()) {
      location_ = ResolveGameLocation(documents);
      game_root_ = location_.root;
      paths_.game_data_root = game_root_;
    }
    std::error_code error;
    entrypoint_present_ = std::filesystem::is_regular_file(location_.entrypoint, error) && !error;
    entrypoint_valid_ = entrypoint_present_ && IsValidEntrypointFile(location_.entrypoint);
    payload_ready_ = location_.payload.files > 0 && location_.payload.bytes > 0;
    if (!has_logged_scan_ || previous_root != game_root_ ||
        previous_entrypoint != location_.entrypoint ||
        previous_payload_files != location_.payload.files ||
        previous_payload_bytes != location_.payload.bytes ||
        was_present != entrypoint_present_ || was_valid != entrypoint_valid_ ||
        was_ready != payload_ready_) {
      REXLOG_INFO("Wolverine launcher scan: xex_present={}, xex_valid={}, payload_files={}, payload_bytes={}, root={}, source_xex={}",
                  entrypoint_present_, entrypoint_valid_, location_.payload.files,
                  location_.payload.bytes, game_root_.string(),
                  location_.entrypoint.string());
      has_logged_scan_ = true;
    }
    last_scan_ = std::chrono::steady_clock::now();
  }

  rex::PathConfig paths_;
  std::function<void(rex::PathConfig)> resume_;
  GameLocation location_{};
  std::filesystem::path game_root_;
  std::chrono::steady_clock::time_point last_scan_{};
  std::string launch_error_;
  bool entrypoint_present_ = false;
  bool entrypoint_valid_ = false;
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

  // The touch overlay is part of the iOS play surface. Keep it available even
  // when a previous preferences file disabled touchscreen controls.
  REXCVAR_SET(touch_controls, true);

  // The iOS SDK fork supplied a Skate 3 log path in its default argument list.
  // Override it before ReXGlue initializes logging so every session writes a
  // Wolverine-named log in the app's Files-visible Documents folder.
  REXCVAR_SET(log_file, (documents / "XOWUE2iOS.log").string());
}

std::optional<rex::PathConfig> WolverineApp::OnFinalizePaths(
    const rex::PathConfig& defaults,
    std::function<void(rex::PathConfig)> resume) {
  // Always show the launcher. This keeps the app useful before the user stages
  // the game and prevents ReXGlue from quitting on a missing game_data_root.
  auto start_game = [this, resume = std::move(resume)](rex::PathConfig paths) mutable {
    REXCVAR_SET(touch_controls, true);
    new WolverineTouchHudDialog(imgui_drawer());
    if (resume) {
      resume(std::move(paths));
    }
  };
  new WolverineLauncherDialog(imgui_drawer(), defaults, std::move(start_game));
  return std::nullopt;
}
