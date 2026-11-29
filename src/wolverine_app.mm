#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <Foundation/Foundation.h>
#include <imgui.h>
#include <rex/cvar.h>
#include <rex/input/touch_input_driver.h>
#include <rex/logging.h>
#include <rex/ppc.h>
#include <rex/ui/imgui_dialog.h>
#include <rex/ui/imgui_drawer.h>

#include <array>
#include <algorithm>
#include <cfloat>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <string>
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

bool HasEntrypointFile(const std::filesystem::path& game_root) {
  std::error_code error;
  return std::filesystem::is_regular_file(game_root / "default.xex", error) &&
         !error;
}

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

std::filesystem::path ResolveGameRoot(const std::filesystem::path& documents) {
  const auto candidates = GameRootCandidates(documents);
  for (const auto& candidate : candidates) {
    if (IsValidEntrypoint(candidate)) {
      return candidate;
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
          return it->path();
        }
      }
      it.increment(error);
    }
    if (directories_checked >= 256) {
      break;
    }
  }

  // If a file exists but is malformed, keep its directory visible so the UI
  // can report that state instead of silently saying no files were found.
  for (const auto& candidate : candidates) {
    if (HasEntrypointFile(candidate)) {
      return candidate;
    }
  }
  return documents / "game";
}

ImU32 HudColor(float r, float g, float b, float a) {
  return ImGui::ColorConvertFloat4ToU32(ImVec4(r, g, b, a));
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
    const auto state = rex::input::touch::GetTouchVisualState();
    const float shorter_side = std::min(io.DisplaySize.x, io.DisplaySize.y);
    const float opacity = std::clamp(
        float(REXCVAR_GET(touch_opacity)), 0.0f, 2.0f);
    if (opacity <= 0.0f) {
      return;
    }

    ImDrawList* draw = ImGui::GetForegroundDrawList();
    const ImU32 white = HudColor(1.0f, 0.96f, 0.86f, 0.95f);
    const ImU32 gold = HudColor(1.0f, 0.68f, 0.18f, 0.88f);
    const ImU32 idle_fill = HudColor(0.035f, 0.043f, 0.055f,
                                     std::clamp(0.26f * opacity, 0.0f, 0.65f));
    const ImU32 pressed_fill = HudColor(1.0f, 0.58f, 0.10f,
                                        std::clamp(0.80f * opacity, 0.0f, 1.0f));
    const ImU32 muted = HudColor(0.82f, 0.86f, 0.93f,
                                 std::clamp(0.78f * opacity, 0.0f, 1.0f));
    const float line = std::max(2.0f, shorter_side * 0.0022f);

    for (size_t i = 0; i < count; ++i) {
      const auto& control = controls[i];
      const float radius = control.radius * shorter_side;
      const ImVec2 center(control.centre_x * io.DisplaySize.x,
                          control.centre_y * io.DisplaySize.y);
      const bool pressed = state.active &&
          state.pressed[size_t(control.id)];
      const ImU32 fill = pressed ? pressed_fill : idle_fill;
      const ImU32 outline = pressed ? white : gold;

      if (control.is_stick) {
        draw->AddCircleFilled(center, radius, fill, 40);
        draw->AddCircle(center, radius, outline, 40, line);
        const float x = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_x : state.right_x;
        const float y = control.id == rex::input::touch::TouchControlId::kLeftStick
                            ? state.left_y : state.right_y;
        const ImVec2 thumb(center.x + x * radius * 0.65f,
                           center.y - y * radius * 0.65f);
        const float thumb_radius = radius * 0.38f;
        draw->AddCircleFilled(thumb, thumb_radius,
                              HudColor(0.97f, 0.70f, 0.31f,
                                       std::clamp(0.34f * opacity, 0.0f, 0.75f)), 32);
        draw->AddCircle(thumb, thumb_radius, outline, 32, line);
        continue;
      }

      draw->AddCircleFilled(center, radius, fill, 32);
      draw->AddCircle(center, radius, outline, 32, line);

      const char* label = control.label ? control.label : "";
      if (control.glyph == rex::input::touch::TouchGlyph::kUp ||
          control.glyph == rex::input::touch::TouchGlyph::kDown ||
          control.glyph == rex::input::touch::TouchGlyph::kLeft ||
          control.glyph == rex::input::touch::TouchGlyph::kRight) {
        const float half = radius * 0.36f;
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
        draw->AddTriangleFilled(a, b, c, white);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kBack) {
        draw->AddLine(ImVec2(center.x + radius * 0.25f, center.y - radius * 0.35f),
                      ImVec2(center.x - radius * 0.22f, center.y), white, line * 1.8f);
        draw->AddLine(ImVec2(center.x - radius * 0.22f, center.y),
                      ImVec2(center.x + radius * 0.25f, center.y + radius * 0.35f), white, line * 1.8f);
      } else if (control.glyph == rex::input::touch::TouchGlyph::kStart) {
        draw->AddLine(ImVec2(center.x - radius * 0.35f, center.y - radius * 0.12f),
                      ImVec2(center.x + radius * 0.35f, center.y - radius * 0.12f), white, line * 1.8f);
        draw->AddLine(ImVec2(center.x - radius * 0.35f, center.y + radius * 0.12f),
                      ImVec2(center.x + radius * 0.35f, center.y + radius * 0.12f), white, line * 1.8f);
      } else {
        const float text_size = std::clamp(radius * 0.60f, 16.0f, 34.0f);
        const ImVec2 size = imgui_drawer()->ui_font_bold()->CalcTextSizeA(
            text_size, FLT_MAX, 0.0f, label);
        draw->AddText(imgui_drawer()->ui_font_bold(), text_size,
                      ImVec2(center.x - size.x * 0.5f,
                             center.y - size.y * 0.5f),
                      white, label);
      }
    }

    const char* badge = state.active ? "CONTROLES TOUCH ATIVOS"
                                     : "TOUCH ATIVADO NAS CONFIGURACOES";
    const ImVec2 badge_size = imgui_drawer()->ui_font_semibold()->CalcTextSizeA(
        16.0f, FLT_MAX, 0.0f, badge);
    const ImVec2 badge_pos(18.0f, 18.0f);
    draw->AddRectFilled(ImVec2(badge_pos.x - 10.0f, badge_pos.y - 6.0f),
                        ImVec2(badge_pos.x + badge_size.x + 10.0f,
                               badge_pos.y + badge_size.y + 6.0f),
                        HudColor(0.035f, 0.043f, 0.055f, 0.76f), 10.0f);
    draw->AddText(imgui_drawer()->ui_font_semibold(), 16.0f, badge_pos, muted, badge);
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

    const float dpi_scale = std::max(1.0f, ImGui::GetStyle().FontScaleDpi);
    const float width = std::max(320.0f, io.DisplaySize.x * 0.82f);
    const float height = std::max(280.0f, io.DisplaySize.y * 0.86f);
    const ImVec4 background(0.035f, 0.043f, 0.055f, 1.0f);
    const ImVec4 panel(0.075f, 0.086f, 0.105f, 1.0f);
    const ImVec4 gold(0.96f, 0.68f, 0.16f, 1.0f);
    const ImVec4 gold_hover(1.0f, 0.77f, 0.27f, 1.0f);
    const ImVec4 text(0.94f, 0.95f, 0.97f, 1.0f);
    const ImVec4 muted(0.64f, 0.69f, 0.76f, 1.0f);
    const ImVec4 ready(0.35f, 0.84f, 0.55f, 1.0f);
    const ImVec4 missing(1.0f, 0.48f, 0.39f, 1.0f);

    ImGui::PushStyleColor(ImGuiCol_WindowBg, background);
    ImGui::PushStyleColor(ImGuiCol_ChildBg, panel);
    ImGui::PushStyleColor(ImGuiCol_Border, ImVec4(0.20f, 0.23f, 0.28f, 1.0f));
    ImGui::PushStyleColor(ImGuiCol_Text, text);
    ImGui::PushStyleColor(ImGuiCol_TextDisabled, muted);
    ImGui::PushStyleColor(ImGuiCol_Button, gold);
    ImGui::PushStyleColor(ImGuiCol_ButtonHovered, gold_hover);
    ImGui::PushStyleColor(ImGuiCol_ButtonActive, ImVec4(0.84f, 0.52f, 0.08f, 1.0f));
    ImGui::PushStyleVar(ImGuiStyleVar_WindowRounding, 20.0f * dpi_scale);
    ImGui::PushStyleVar(ImGuiStyleVar_WindowPadding,
                        ImVec2(28.0f * dpi_scale, 24.0f * dpi_scale));
    ImGui::PushStyleVar(ImGuiStyleVar_ItemSpacing,
                        ImVec2(14.0f * dpi_scale, 12.0f * dpi_scale));
    ImGui::PushStyleVar(ImGuiStyleVar_FrameRounding, 12.0f * dpi_scale);
    ImGui::PushStyleVar(ImGuiStyleVar_FramePadding,
                        ImVec2(20.0f * dpi_scale, 15.0f * dpi_scale));

    ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x * 0.5f,
                                   io.DisplaySize.y * 0.5f),
                            ImGuiCond_Always, ImVec2(0.5f, 0.5f));
    ImGui::SetNextWindowSize(ImVec2(width, height), ImGuiCond_Always);
    ImGui::Begin("##xowue2ios_launcher", nullptr,
                 ImGuiWindowFlags_NoTitleBar | ImGuiWindowFlags_NoCollapse |
                     ImGuiWindowFlags_NoResize | ImGuiWindowFlags_NoSavedSettings |
                     ImGuiWindowFlags_NoMove);

    bool launch = false;
    ImGui::PushFont(imgui_drawer()->ui_font_bold(), 30.0f);
    ImGui::TextColored(gold, "WOLVERINE");
    ImGui::PopFont();
    ImGui::PushFont(imgui_drawer()->ui_font_semibold(), 18.0f);
    ImGui::TextDisabled("X-MEN ORIGINS  ·  XOWUE2iOS");
    ImGui::PopFont();
    ImGui::Separator();
    ImGui::Spacing();

    if (entrypoint_valid_) {
      ImGui::PushFont(imgui_drawer()->ui_font_semibold(), 22.0f);
      ImGui::TextColored(ready, "JOGO DETECTADO");
      ImGui::PopFont();
      ImGui::TextWrapped("default.xex encontrado e com cabeçalho XEX2 válido.");
      ImGui::TextDisabled("Pasta selecionada automaticamente:");
      ImGui::TextWrapped("%s", game_root_.string().c_str());
    } else if (entrypoint_present_) {
      ImGui::PushFont(imgui_drawer()->ui_font_semibold(), 22.0f);
      ImGui::TextColored(missing, "ARQUIVO INVÁLIDO");
      ImGui::PopFont();
      ImGui::TextWrapped(
          "Encontrei default.xex, mas o cabeçalho XEX2 não é válido. "
          "Confira se o arquivo foi copiado por completo.");
    } else {
      ImGui::PushFont(imgui_drawer()->ui_font_semibold(), 22.0f);
      ImGui::TextColored(muted, "PROCURANDO O JOGO");
      ImGui::PopFont();
      ImGui::TextWrapped(
          "A detecção é automática. Coloque default.xex e os arquivos extraídos "
          "em game/ no app Arquivos.");
      ImGui::TextDisabled(
          "Também verifico a pasta compartilhada e os contêineres do "
          "LiveContainer.");
    }

    ImGui::Spacing();
    ImGui::Spacing();
    ImGui::PushStyleColor(ImGuiCol_Text, ImVec4(0.08f, 0.07f, 0.05f, 1.0f));
    ImGui::PushFont(imgui_drawer()->ui_font_bold(), 22.0f);
    if (ImGui::Button("INICIAR WOLVERINE", ImVec2(-FLT_MIN, 58.0f * dpi_scale))) {
      Refresh();
      if (entrypoint_valid_) {
        launch = true;
      } else {
        start_requested_without_game_ = true;
      }
    }
    ImGui::PopFont();
    ImGui::PopStyleColor();

    if (start_requested_without_game_ && !entrypoint_valid_) {
      ImGui::Spacing();
      ImGui::TextColored(missing,
                         "Ainda não encontrei default.xex nas pastas verificadas.");
    }

    ImGui::Spacing();
    ImGui::Separator();
    ImGui::PushFont(imgui_drawer()->ui_font_semibold(), 17.0f);
    ImGui::Text("LOCAL RECOMENDADO");
    ImGui::PopFont();
    ImGui::TextWrapped("Arquivos > No Meu iPhone > XOWUE2iOS > game");
    ImGui::TextDisabled(
        "Deixe default.xex diretamente dentro de game/. A pasta é verificada "
        "automaticamente.");

    ImGui::End();
    ImGui::PopStyleVar(5);
    ImGui::PopStyleColor(8);

    if (launch) {
      auto resume = std::move(resume_);
      auto paths = std::move(paths_);
      Close();
      if (resume) {
        resume(std::move(paths));
      }
    }
  }

 private:
  void RefreshWhenDue() {
    const auto now = std::chrono::steady_clock::now();
    if (last_scan_.time_since_epoch().count() == 0 ||
        now - last_scan_ >= std::chrono::milliseconds(1500)) {
      Refresh();
    }
  }

  void Refresh() {
    const auto previous_root = game_root_;
    const bool was_present = entrypoint_present_;
    const bool was_valid = entrypoint_valid_;
    const auto documents = DocumentsDirectory();
    if (!documents.empty()) {
      game_root_ = ResolveGameRoot(documents);
      paths_.game_data_root = game_root_;
    }
    entrypoint_present_ = HasEntrypointFile(game_root_);
    entrypoint_valid_ = entrypoint_present_ && IsValidEntrypoint(game_root_);
    if (!has_logged_scan_ || previous_root != game_root_ ||
        was_present != entrypoint_present_ || was_valid != entrypoint_valid_) {
      REXLOG_INFO("Wolverine launcher scan: xex_present={}, xex_valid={}, root={}",
                  entrypoint_present_, entrypoint_valid_, game_root_.string());
      has_logged_scan_ = true;
    }
    if (entrypoint_valid_) {
      start_requested_without_game_ = false;
    }
    last_scan_ = std::chrono::steady_clock::now();
  }

  rex::PathConfig paths_;
  std::function<void(rex::PathConfig)> resume_;
  std::filesystem::path game_root_;
  std::chrono::steady_clock::time_point last_scan_{};
  bool entrypoint_present_ = false;
  bool entrypoint_valid_ = false;
  bool start_requested_without_game_ = false;
  bool has_logged_scan_ = false;
};

}  // namespace

// The XEX's movie splash path compiles its two shaders at runtime but ignores
// D3DXCompileShader's HRESULT before it dereferences the output blob. Record
// the HRESULT immediately after the call so a failed build does not collapse
// into an opaque guest call through address zero.
void xowue2ios_splash_vertex_compile_probe(PPCRegister& stack_pointer,
                                          PPCRegister& result) {
  REXLOG_INFO("Wolverine splash vertex shader compile HRESULT=0x{:08X} (guest sp=0x{:08X})",
              result.u32, stack_pointer.u32);
}

void xowue2ios_splash_pixel_compile_probe(PPCRegister& stack_pointer,
                                          PPCRegister& result) {
  REXLOG_INFO("Wolverine splash pixel shader compile HRESULT=0x{:08X} (guest sp=0x{:08X})",
              result.u32, stack_pointer.u32);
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
  const auto documents = DocumentsDirectory();
  if (documents.empty()) {
    return;
  }

  const auto game_root = ResolveGameRoot(documents);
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
    new WolverineTouchHudDialog(imgui_drawer());
    if (resume) {
      resume(std::move(paths));
    }
  };
  new WolverineLauncherDialog(imgui_drawer(), defaults, std::move(start_game));
  return std::nullopt;
}
