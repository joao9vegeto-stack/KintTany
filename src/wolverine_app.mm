#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <Foundation/Foundation.h>
#include <imgui.h>
#include <rex/cvar.h>
#include <rex/logging.h>
#include <rex/ui/imgui_dialog.h>
#include <rex/ui/imgui_drawer.h>

#include <array>
#include <algorithm>
#include <cfloat>
#include <chrono>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <functional>
#include <string>
#include <utility>
#include <vector>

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
      ImGui::TextDisabled("Pasta selecionada automaticamente: game/");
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

  paths.game_data_root = game_root;
  paths.user_data_root = user_root;
  paths.cache_root = cache_root;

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
  new WolverineLauncherDialog(imgui_drawer(), defaults, std::move(resume));
  return std::nullopt;
}
