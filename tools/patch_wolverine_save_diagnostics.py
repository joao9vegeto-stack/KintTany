#!/usr/bin/env python3
"""Instrument actual XAM saves in native Wolverine without touching game data.

The pinned ReXGlue XAM ContentManager stores XCONTENT saved games under the
writable user_data_root, independently of the UE3 cache: mount. This patch
records Create/Open/Close operations to diagnose real guest save behavior.

IMPORTANT: --check-only validates ALL hooks and does not modify the SDK.
Use it BEFORE running expensive macOS AOT or iOS compilation.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

SDK_REVISION = "68d11470a0500f6b15f7426d90999ee73aba7b6c"

# Match FUNCTION HEADERS rather than exact indentation in multiple lines.
# The original implementation has 39 spaces on the continuation, not 40.
HOOKS = (
    (
        "Wolverine XAM save CREATE",
        re.compile(
            r"^X_RESULT ContentManager::CreateContent\("
            r"const std::string_view root_name, uint64_t xuid,\r?\n"
            r"[ \t]+const XCONTENT_AGGREGATE_DATA& data\) \{\r?\n",
            re.MULTILINE,
        ),
        """  // Wolverine: real XAM game-save creation, NOT an artificial checkpoint.
  if (data.content_type == XContentType::kSavedGame) {
    REXLOG_INFO("Wolverine XAM save CREATE: xuid={:016X} title={:08X} name={} path={}",
                xuid, uint32_t(data.title_id), data.file_name(),
                ResolvePackagePath(xuid, data).string());
  }
""",
    ),
    (
        "Wolverine XAM save OPEN",
        re.compile(
            r"^X_RESULT ContentManager::OpenContent\("
            r"const std::string_view root_name, uint64_t xuid,\r?\n"
            r"[ \t]+const XCONTENT_AGGREGATE_DATA& data,\r?\n"
            r"[ \t]+uint32_t& content_license\) \{\r?\n",
            re.MULTILINE,
        ),
        """  if (data.content_type == XContentType::kSavedGame) {
    const auto wolverine_save_path = ResolvePackagePath(xuid, data);
    REXLOG_INFO("Wolverine XAM save OPEN: xuid={:016X} name={} exists={} path={}",
                xuid, data.file_name(),
                std::filesystem::exists(wolverine_save_path),
                wolverine_save_path.string());
  }
""",
    ),
    (
        "Wolverine XAM content CLOSE",
        re.compile(
            r"^X_RESULT ContentManager::CloseContent\("
            r"const std::string_view root_name\) \{\r?\n",
            re.MULTILINE,
        ),
        """  REXLOG_INFO("Wolverine XAM content CLOSE: root={}", root_name);
""",
    ),
)


def patch_contents(source: str) -> tuple[str, list[str]]:
    outcomes: list[str] = []
    for marker, pattern, injected in HOOKS:
        count = source.count(marker)
        if count > 1:
            raise RuntimeError(f"Duplicate save diagnostic marker: {marker}")
        if count == 1:
            outcomes.append(f"{marker}: already patched")
            continue
        matches = list(pattern.finditer(source))
        if len(matches) != 1:
            raise RuntimeError(
                f"{marker}: expected 1 SDK function signature, found {len(matches)}. "
                "Build stopped by early preflight; inspect pinned ContentManager."
            )
        end = matches[0].end()
        source = source[:end] + injected + source[end:]
        outcomes.append(f"{marker}: validated")
    return source, outcomes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    parser.add_argument("--check-only", action="store_true",
                        help="verify all hooks without modifying SDK")
    args = parser.parse_args()
    sdk = args.sdk.resolve()
    revision = subprocess.check_output(
        ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
    ).strip()
    if revision != SDK_REVISION:
        raise RuntimeError(f"Pinned ReXGlue SDK changed: {revision}")

    source_file = sdk / "src/system/xam/content_manager.cpp"
    original = source_file.read_text(encoding="utf-8")
    patched, outcomes = patch_contents(original)  # validate all, then commit
    for item in outcomes:
        print("XOWUE2iOS XAM " + item)
    if args.check_only:
        print("XOWUE2iOS XAM save diagnostics preflight OK")
        return 0
    if patched != original:
        temp = source_file.with_suffix(".cpp.xowue2ios.tmp")
        temp.write_text(patched, encoding="utf-8")
        temp.replace(source_file)
    print("XOWUE2iOS XAM save diagnostics applied; game save logic untouched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
