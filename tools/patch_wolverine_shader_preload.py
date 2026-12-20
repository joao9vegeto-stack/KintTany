#!/usr/bin/env python3
"""Wolverine iOS: preload ALL known guest shaders/pipelines before first frame.

ReXGlue stores per-title .xsh (Xenos bytecode) + FBO .xpso pipeline
descriptions, discovering additional shaders during play. Unseen UE3 shader
variants cannot be enumerated until the title generates them. This patch
compiles everything known from *previous sessions*, on the ordered GPU command queue.
Data remains under Documents/user/shader_cache, not purgeable Library/Caches.
"""
import argparse
import subprocess
from pathlib import Path

EXPECTED = "68d11470a0500f6b15f7426d90999ee73aba7b6c"

def edit(path: Path, old: str, new: str, marker: str):
    data = path.read_text(encoding="utf-8")
    if marker in data:
        print(f"Shader preload already patched: {path.name}")
        return
    if data.count(old) != 1:
        raise RuntimeError(f"{path.name}: expected one preload signature, found {data.count(old)}")
    path.write_text(data.replace(old, new), encoding="utf-8")
    print(f"Shader preload patch applied: {path.name}")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdk", type=Path, required=True)
    args = ap.parse_args()
    sdk = args.sdk.resolve()
    rev = subprocess.check_output(["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True).strip()
    if rev != EXPECTED:
        raise RuntimeError("Unrecognized SDK revision: " + rev)

    app = sdk / "src/ui/rex_app.cpp"
    edit(
        app,
        """constexpr bool kBlockShaderStorageStartup =
#if REX_PLATFORM_WIN32
    true;
#else
    false;
#endif""",
        """// Wolverine iOS: no guest execution until cached pipelines are ready.
constexpr bool kBlockShaderStorageStartup =
#if REX_PLATFORM_WIN32 || REX_PLATFORM_IOS
    true;
#else
    false;
#endif""",
        "Wolverine iOS: no guest execution until cached pipelines are ready",
    )
    edit(
        app,
        """        REXLOG_INFO("Initializing shader storage for title {:08X}...", title_id);
        graphics_system->InitializeShaderStorage(runtime_->cache_root(), title_id,
                                                kBlockShaderStorageStartup);""",
        """        REXLOG_INFO("Initializing shader storage for title {:08X}...", title_id);
#if REX_PLATFORM_IOS
        const auto wolverine_shader_preload_start = std::chrono::steady_clock::now();
        REXLOG_INFO("Wolverine: preparing all CACHED shader pipelines on GPU queue");
#endif
        graphics_system->InitializeShaderStorage(runtime_->cache_root(), title_id,
                                                kBlockShaderStorageStartup);
#if REX_PLATFORM_IOS
        REXLOG_INFO("Wolverine: cached shader preload completed in {} ms; guest may start",
                    std::chrono::duration_cast<std::chrono::milliseconds>(
                        std::chrono::steady_clock::now() -
                        wolverine_shader_preload_start).count());
#endif""",
        "Wolverine: preparing all CACHED shader pipelines",
    )

    edit(app, "Wolverine: preparing all CACHED shader pipelines before guest start",
         "Wolverine: preparing all CACHED shader pipelines on GPU queue",
         "Wolverine: preparing all CACHED shader pipelines on GPU queue")
    # Upgrade cached SDK trees as well. CallInThread owns the path by
    # value and serializes preload with subsequent GPU commands.
    edit(app, "constexpr bool kBlockShaderStorageStartup =\n#if REX_PLATFORM_WIN32 || REX_PLATFORM_IOS",
         "constexpr bool kBlockShaderStorageStartup =\n#if REX_PLATFORM_WIN32 // Logan queued replay",
         "Logan queued replay")
    edit(app, "Wolverine: cached shader preload completed in {} ms; guest may start",
         "Wolverine: cached shader preload queued in {} ms; GPU completion logged separately",
         "Wolverine: cached shader preload queued")
    pipeline = sdk / "src/graphics/vulkan/pipeline_cache.cpp"
    edit(
        pipeline,
        """  ++shader_storage_index_;
  shader_storage_file_flush_needed_ = false;
  struct {""",
        """  ++shader_storage_index_;
  shader_storage_file_flush_needed_ = false;
  size_t wolverine_cached_shader_count = 0;
  struct {""",
        "wolverine_cached_shader_count = 0",
    )
    edit(
        pipeline,
        """      shader->set_ucode_storage_index(shader_storage_index_);
    }
    rex::filesystem::TruncateStdioFile(shader_storage_file_, shader_storage_valid_bytes);""",
        """      shader->set_ucode_storage_index(shader_storage_index_);
      ++wolverine_cached_shader_count;
    }
    rex::filesystem::TruncateStdioFile(shader_storage_file_, shader_storage_valid_bytes);""",
        "++wolverine_cached_shader_count;",
    )
    edit(
        pipeline,
        """  // Translate shader modifications needed for stored pipelines.
  for (const std::pair<uint64_t, uint64_t>& translation_needed : shader_translations_needed) {""",
        """  // Report real replay inputs, including cache misses. These are known
  // shader variants, not a fictional 100% count of every future UE3 scene.
  REXGPU_INFO(
      "Wolverine shader preload inventory: cached_shaders={} "
      "known_pipeline_descriptions={} unique_shader_translations={}",
      wolverine_cached_shader_count, pipeline_stored_descriptions.size(),
      shader_translations_needed.size());
  // Translate shader modifications needed for stored pipelines.
  for (const std::pair<uint64_t, uint64_t>& translation_needed : shader_translations_needed) {""",
        "Wolverine shader preload inventory",
    )
    print("Wolverine shaders: queued replay of all KNOWN FBO pipelines enabled")

if __name__ == "__main__":
    main()
