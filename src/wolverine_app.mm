#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <Foundation/Foundation.h>
#include <imgui.h>
#include <rex/cvar.h>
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

std::filesystem::path ResolveGameRoot(const std::filesystem::path& documents) {
  const auto current_root = documents / "game";
  const auto previous_root = documents / "XOWUE2iOS" / "game";
  if (IsValidEntrypoint(current_root)) {
    return current_root;
  }
  // Preserve the folder used by the first IPA so the user can test this build
  // without moving the game dump again.
  if (IsValidEntrypoint(previous_root)) {
    return previous_root;
  }
  return current_root;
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

    // ImGuiDrawer uses physical pixels for both layout and touch coordinates.
    // A fixed 520x360 window was only about one fifth of an iPhone 17 Pro's
    // landscape width and clipped the buttons below the fold.
    const float width = std::max(280.0f, io.DisplaySize.x * 0.94f);
    const float height = std::max(240.0f, io.DisplaySize.y * 0.90f);
    ImGui::SetNextWindowPos(ImVec2(io.DisplaySize.x * 0.5f,
                                   io.DisplaySize.y * 0.5f),
                            ImGuiCond_Always, ImVec2(0.5f, 0.5f));
    ImGui::SetNextWindowSize(ImVec2(width, height), ImGuiCond_Always);
    ImGui::Begin("X-Men Origins: Wolverine", nullptr,
                 ImGuiWindowFlags_NoCollapse | ImGuiWindowFlags_NoResize |
                     ImGuiWindowFlags_NoSavedSettings | ImGuiWindowFlags_NoMove);

    ImGui::TextWrapped("XOWUE2iOS");
    ImGui::Separator();
    if (entrypoint_valid_) {
      ImGui::TextWrapped("Jogo localizado: default.xex com cabeçalho XEX2 válido.");
    } else if (entrypoint_present_) {
      ImGui::TextWrapped(
          "default.xex foi encontrado, mas não tem um cabeçalho XEX2 válido. "
          "Confira o arquivo copiado.");
    } else {
      ImGui::TextWrapped("Aguardando os arquivos do jogo.");
    }

    ImGui::Spacing();

    // Keep both controls at the top of the window. On the previous build the
    // explanatory text pushed them below the clipped 360 px window, so the
    // user could see a valid XEX but could never start it.
    const float button_height =
        std::max(56.0f, ImGui::GetTextLineHeightWithSpacing() * 2.0f);
    ImGui::BeginDisabled(!entrypoint_valid_);
    const bool launch = ImGui::Button("Iniciar Wolverine", ImVec2(-FLT_MIN, button_height));
    ImGui::EndDisabled();
    if (launch && entrypoint_valid_) {
      auto resume = std::move(resume_);
      auto paths = std::move(paths_);
      ImGui::End();
      Close();
      if (resume) {
        resume(std::move(paths));
      }
      return;
    }
    if (ImGui::Button("Atualizar pasta do jogo", ImVec2(-FLT_MIN, button_height))) {
      Refresh();
    }

    ImGui::Spacing();
    ImGui::Separator();
    ImGui::TextWrapped("Pasta detectada: %s", game_root_.string().c_str());
    ImGui::TextWrapped(
        "No app Arquivos, copie o conteúdo extraído do jogo para "
        "No Meu iPhone > XOWUE2iOS > game, incluindo default.xex.");

    ImGui::End();
  }

 private:
  void RefreshWhenDue() {
    const auto now = std::chrono::steady_clock::now();
    if (last_scan_.time_since_epoch().count() == 0 ||
        now - last_scan_ >= std::chrono::milliseconds(750)) {
      Refresh();
    }
  }

  void Refresh() {
    // Resolve both supported Files locations on every scan. Users often copy
    // the dump after opening the launcher; retaining only the path selected at
    // app startup made that valid copy invisible until a relaunch.
    const auto documents = DocumentsDirectory();
    if (!documents.empty()) {
      game_root_ = ResolveGameRoot(documents);
      paths_.game_data_root = game_root_;
    }

    const auto xex = game_root_ / "default.xex";
    std::error_code error;
    entrypoint_present_ = std::filesystem::is_regular_file(xex, error) && !error;
    entrypoint_valid_ = entrypoint_present_ && IsValidEntrypoint(game_root_);
    last_scan_ = std::chrono::steady_clock::now();
  }

  rex::PathConfig paths_;
  std::function<void(rex::PathConfig)> resume_;
  std::filesystem::path game_root_;
  std::chrono::steady_clock::time_point last_scan_{};
  bool entrypoint_present_ = false;
  bool entrypoint_valid_ = false;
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
