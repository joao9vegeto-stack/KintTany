#include "wolverine_app.h"

#include "xowue2ios_init.h"

#include <cstdlib>
#include <filesystem>

std::unique_ptr<rex::ui::WindowedApp> WolverineApp::Create(
    rex::ui::WindowedAppContext& context) {
  return std::unique_ptr<WolverineApp>(
      new WolverineApp(context, "xowue2ios", xowue2ios_PPCImageConfig));
}

void WolverineApp::OnConfigurePaths(rex::PathConfig& paths) {
  const char* home = std::getenv("HOME");
  if (home == nullptr || *home == '\0') {
    return;
  }

  const std::filesystem::path container(home);
  const auto shared_root = container / "Documents" / "XOWUE2iOS";
  const auto user_root =
      container / "Library" / "Application Support" / "XOWUE2iOS";
  const auto cache_root = container / "Library" / "Caches" / "XOWUE2iOS";

  std::error_code error;
  std::filesystem::create_directories(shared_root, error);
  error.clear();
  std::filesystem::create_directories(user_root, error);
  error.clear();
  std::filesystem::create_directories(cache_root, error);

  paths.game_data_root = shared_root / "game";
  paths.user_data_root = user_root;
  paths.cache_root = cache_root;
}
