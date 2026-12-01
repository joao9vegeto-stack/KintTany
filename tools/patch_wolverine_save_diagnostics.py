#!/usr/bin/env python3
"""Wolverine native XAM save diagnostics without changing guest save semantics.

Actual game saves use XamContentCreate/Open/Close in the original recompiled
game and XUID/41560816/00000001 packages in user_root. Do not fabricate
checkpoints or redirect cache:\\ (the pinned SDK deliberately leaves cache:
unmounted to preserve a known UE3 fallback).
"""
import argparse
import subprocess
from pathlib import Path

EXPECTED="68d11470a0500f6b15f7426d90999ee73aba7b6c"

def patch(path: Path, old: str, new: str, marker: str):
    content=path.read_text(encoding="utf-8")
    if marker in content:
        print("Wolverine XAM saves: already instrumented",path)
        return
    if content.count(old)!=1:
        raise RuntimeError(f"{path}: missing or ambiguous save hook {old[:60]!r}")
    path.write_text(content.replace(old,new),encoding="utf-8")
    print("Wolverine XAM saves: instrumented",path.name)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--sdk",type=Path,required=True)
    args=ap.parse_args()
    sdk=args.sdk.resolve()
    rev=subprocess.check_output(["git","-C",str(sdk),"rev-parse","HEAD"],
                                text=True).strip()
    if rev!=EXPECTED: raise RuntimeError("SDK revision mismatch")
    content=sdk/"src/system/xam/content_manager.cpp"
    patch(content,
        """X_RESULT ContentManager::CreateContent(const std::string_view root_name, uint64_t xuid,
                                        const XCONTENT_AGGREGATE_DATA& data) {
  {""",
        """X_RESULT ContentManager::CreateContent(const std::string_view root_name, uint64_t xuid,
                                        const XCONTENT_AGGREGATE_DATA& data) {
  // Wolverine save writes are XAM package operations, separate from cache:\\.
  // Log the exact path and XUID, without mutating the package or guest data.
  if (data.content_type == XContentType::kSavedGame) {
    REXLOG_INFO("Wolverine XAM save CREATE: xuid={:016X} title={:08X} name={} path={}",
                xuid, uint32_t(data.title_id), data.file_name(),
                ResolvePackagePath(xuid,data).string());
  }
  {""",
        "Wolverine XAM save CREATE",
    )
    patch(content,
        """  auto package_path = ResolvePackagePath(xuid, data);
  if (!std::filesystem::exists(package_path)) {
    return X_ERROR_FILE_NOT_FOUND;
  }
  auto package = ResolvePackage(root_name, xuid, data);""",
        """  auto package_path = ResolvePackagePath(xuid, data);
  if (data.content_type == XContentType::kSavedGame) {
    REXLOG_INFO("Wolverine XAM save OPEN: xuid={:016X} name={} exists={} path={}",
                xuid, data.file_name(), std::filesystem::exists(package_path),
                package_path.string());
  }
  if (!std::filesystem::exists(package_path)) {
    return X_ERROR_FILE_NOT_FOUND;
  }
  auto package = ResolvePackage(root_name, xuid, data);""",
        "Wolverine XAM save OPEN",
    )
    patch(content,
        """X_RESULT ContentManager::CloseContent(const std::string_view root_name) {
  ContentPackage* package = nullptr;""",
        """X_RESULT ContentManager::CloseContent(const std::string_view root_name) {
  REXLOG_INFO("Wolverine XAM content CLOSE: root={}", root_name);
  ContentPackage* package = nullptr;""",
        "Wolverine XAM content CLOSE",
    )
    print("Wolverine XAM: save operations traced; host saves remain in Documents/user")

if __name__=="__main__":
    main()
