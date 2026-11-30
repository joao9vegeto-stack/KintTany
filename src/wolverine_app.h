#pragma once

#include <functional>
#include <memory>
#include <optional>
#include <rex/rex_app.h>

namespace rex::ui {
class SimpleSettingsDialog;
}

class WolverineApp final : public rex::ReXApp {
 public:
  using rex::ReXApp::ReXApp;

  static std::unique_ptr<rex::ui::WindowedApp> Create(
      rex::ui::WindowedAppContext& context);

 protected:
  void OnShutdown() override;
  void OnConfigurePaths(rex::PathConfig& paths) override;
  std::optional<rex::PathConfig> OnFinalizePaths(
      const rex::PathConfig& defaults,
      std::function<void(rex::PathConfig)> resume) override;

 private:
  rex::ui::SimpleSettingsDialog* settings_dialog_ = nullptr;
  bool settings_visible_ = false;
  bool touch_layout_needs_viewport_fit_ = false;
};
