#!/usr/bin/env python3
"""Apply Wolverine's writable data and log paths to the pinned ReXGlue SDK."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"
OLD = """std::filesystem::path GetAppRootFolder() {
  auto folder = GetExecutableFolder();
"""
NEW = """std::filesystem::path GetAppRootFolder() {
#if defined(__APPLE__) && TARGET_OS_IPHONE
  // iOS app bundles are read-only. Keep config and logs in Files-visible Documents.
  if (const char* home = ::getenv("HOME"); home && *home) {
    const auto root = std::filesystem::path(home) / "Documents" / "XOWUE2iOS";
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
    // The executable bundle is read-only. Keep session logs in Files-visible Documents.
    if (const char* home = ::getenv("HOME"); home && *home) {
      log_config.log_dir = (std::filesystem::path(home) / "Documents" /
                            "XOWUE2iOS" / "logs").string();
    } else {
      log_config.log_dir = (user_data_root_ / "logs").string();
    }
#else
    log_config.log_dir = (exe_dir / "logs").string();
#endif
  }
"""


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

    source = sdk / "src/core/filesystem_posix.cpp"
    text = source.read_text(encoding="utf-8")
    if NEW not in text:
        if text.count(OLD) != 1:
            parser.error("filesystem_posix.cpp anchor differs; refusing to patch an unknown revision")
        source.write_text(text.replace(OLD, NEW, 1), encoding="utf-8", newline="")

    app_source = sdk / "src/ui/rex_app.cpp"
    app_text = app_source.read_text(encoding="utf-8")
    if NEW_LOG not in app_text:
        if app_text.count(OLD_LOG) != 1:
            parser.error("rex_app.cpp log anchor differs; refusing to patch an unknown revision")
        if "#include <cstdlib>" not in app_text:
            include_anchor = "#include <rex/rex_app.h>\n"
            if include_anchor not in app_text:
                parser.error("rex_app.cpp include anchor differs; refusing to patch an unknown revision")
            app_text = app_text.replace(
                include_anchor,
                "#include <rex/rex_app.h>\n\n#include <cstdlib>\n",
                1,
            )
        app_source.write_text(app_text.replace(OLD_LOG, NEW_LOG, 1), encoding="utf-8", newline="")

    print("iOS app path and Files-visible log patches applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
