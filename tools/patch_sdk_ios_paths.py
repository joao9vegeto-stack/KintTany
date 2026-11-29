#!/usr/bin/env python3
"""Apply the Wolverine app-container path fix to the pinned ReXGlue SDK."""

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
  if (const char* home = std::getenv("HOME"); home && *home) {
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
    if NEW in text:
        print("iOS app-container path patch already applied")
        return 0
    if text.count(OLD) != 1:
        parser.error("SDK source anchor differs; refusing to patch an unknown revision")

    source.write_text(text.replace(OLD, NEW, 1), encoding="utf-8", newline="")
    print("iOS app-container path patch applied")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
