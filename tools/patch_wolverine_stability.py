#!/usr/bin/env python3
"""Wolverine Build 51: pinned SDK stability, thermal pacing and single-session logs."""
import argparse
import subprocess
from pathlib import Path

def edit(root, path, old, new):
    p = root / path
    s = p.read_text(encoding="utf-8")
    if new in s:
        return
    if s.count(old) != 1:
        raise RuntimeError(f"{path}: expected exactly one anchor, found {s.count(old)}: {old[:80]}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8", newline="")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", required=True, type=Path)
    root = parser.parse_args().sdk.resolve()
    rev = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    if rev != "68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError(f"Wrong SDK revision: {rev}")
    edit(root, "src/core/logging.cpp", "#include <spdlog/sinks/rotating_file_sink.h>", "#include <spdlog/sinks/rotating_file_sink.h>\n#include <spdlog/sinks/basic_file_sink.h>")
    edit(root, "src/core/logging.cpp", "    auto sink = std::make_shared<spdlog::sinks::rotating_file_sink_mt>(\n        resolved_path, static_cast<size_t>(REXCVAR_GET(log_max_file_size_mb)) * 1024 * 1024,\n        static_cast<size_t>(REXCVAR_GET(log_max_files)), false);", "#if REX_PLATFORM_IOS\n    // Wolverine: one complete log per session; do not rotate away the cause.\n    auto sink = std::make_shared<spdlog::sinks::basic_file_sink_mt>(resolved_path, false);\n#else\n    auto sink = std::make_shared<spdlog::sinks::rotating_file_sink_mt>(\n        resolved_path, static_cast<size_t>(REXCVAR_GET(log_max_file_size_mb)) * 1024 * 1024,\n        static_cast<size_t>(REXCVAR_GET(log_max_files)), false);\n#endif")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "REXCVAR_DECLARE(double, native_render_output_scale);", "REXCVAR_DECLARE(double, native_render_output_scale);\n#if REX_PLATFORM_IOS\nextern \"C\" bool xowue2ios_gpu_foreground();\nextern \"C\" double xowue2ios_effective_fps_cap(double requested);\n#endif")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  const double cap = REXCVAR_GET(xowue2ios_guest_fps_cap);", "  double cap = REXCVAR_GET(xowue2ios_guest_fps_cap);\n#if REX_PLATFORM_IOS\n  cap = xowue2ios_effective_fps_cap(cap);\n#endif")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  if (!rex::graphics::IsAppForeground()) {", "  if (!rex::graphics::IsAppForeground()\n#if REX_PLATFORM_IOS\n      || !xowue2ios_gpu_foreground()\n#endif\n  ) {")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  bool is_opening_frame = is_guest_command && !frame_open_;", "#if REX_PLATFORM_IOS\n  // Avoid starting GPU work while UIKit has revoked foreground access.\n  while (worker_running_ && !xowue2ios_gpu_foreground()) {\n    std::this_thread::sleep_for(std::chrono::milliseconds(20));\n  }\n  if (!xowue2ios_gpu_foreground()) return false;\n#endif\n  bool is_opening_frame = is_guest_command && !frame_open_;")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "    VkResult submit_result;\n    {\n      rex::perf::ScopedCounterTimer execute_command_lists_timer(", "#if REX_PLATFORM_IOS\n    // Recheck immediately before submission; the app can background mid-frame.\n    while (worker_running_ && !xowue2ios_gpu_foreground()) {\n      std::this_thread::sleep_for(std::chrono::milliseconds(20));\n    }\n    if (!xowue2ios_gpu_foreground()) return false;\n#endif\n    VkResult submit_result;\n    {\n      rex::perf::ScopedCounterTimer execute_command_lists_timer(")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "      REXGPU_ERROR(\"Failed to await submission completion Vulkan fences\");", "      static thread_local uint64_t fence_failure_count = 0;\n      const uint64_t n = ++fence_failure_count;\n      if (n <= 4 || (n & 511) == 0) {\n        REXGPU_ERROR(\"Failed to await submission completion Vulkan fences: result={} count={}\",\n                     int(wait_result), n);\n      }")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "      if (ui::Presenter* wait_presenter = graphics_system_->presenter()) {", "      const auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(\n          std::chrono::steady_clock::now() - wait_start).count();\n      static thread_local auto last_stall_report = std::chrono::steady_clock::time_point{};\n      const auto stall_now = std::chrono::steady_clock::now();\n      if (elapsed_ms >= 50 && (last_stall_report == std::chrono::steady_clock::time_point{} ||\n                               stall_now - last_stall_report >= std::chrono::seconds(1))) {\n        last_stall_report = stall_now;\n        REXGPU_WARN(\"Wolverine GPU fence stall: frame={} wait_ms={} result={} await={} completed={}\",\n                    frame_current_, elapsed_ms, int(wait_result), await_submission, submission_completed_);\n      }\n      if (ui::Presenter* wait_presenter = graphics_system_->presenter()) {")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  auto draw_fail = [&](const char* stage) {\n    auto vgt_draw_initiator", "  auto draw_fail = [&](const char* stage) {\n    if (std::string_view(stage) == \"begin_submission\") {\n      static thread_local uint64_t failed_begins = 0;\n      const uint64_t n = ++failed_begins;\n      if (n > 4 && (n & 511) != 0) return false;\n      REXGPU_WARN(\"Wolverine begin_submission failures={}\", n);\n    }\n    auto vgt_draw_initiator")
    edit(root, "src/graphics/command_processor.cpp", "      if (!draw_succeeded) {\n        auto vgt_output_path_cntl", "      if (!draw_succeeded) {\n        static thread_local uint64_t backend_failures = 0;\n        const uint64_t n = ++backend_failures;\n        if (n > 8 && (n & 511) != 0) return true;\n        REXGPU_WARN(\"Wolverine backend draw failures={}\", n);\n        auto vgt_output_path_cntl")
    edit(root, "src/graphics/pipeline/shader/spirv_translator_fetch.cpp", "                  builder_->createBinOp(spv::OpFOrdLessThan, type_bool_, layer_max_gradient,\n                                        builder_->makeFloatConstant(1.0f));", "                  // A footprint greater than one texel is minification, not magnification.\n                  builder_->createBinOp(spv::OpFOrdGreaterThan, type_bool_, layer_max_gradient,\n                                        builder_->makeFloatConstant(1.0f));")
    edit(root, "src/graphics/vulkan/pipeline_cache.cpp", "      if (storage_write_thread_shutdown_) {\n        return;\n      }\n      if (!storage_write_shader_queue_.empty()) {", "      if (storage_write_thread_shutdown_ && storage_write_shader_queue_.empty() &&\n          storage_write_pipeline_queue_.empty()) {\n        fflush(shader_storage_file_);\n        fflush(pipeline_storage_file_);\n        return;\n      }\n      if (!storage_write_shader_queue_.empty()) {")
    edit(root, "src/graphics/vulkan/pipeline_cache.cpp", "      if (!shader && !write_pipeline) {\n        storage_write_request_cond_.wait(lock);\n        continue;\n      }", "      if (!shader && !write_pipeline) {\n        if (flush_shaders || flush_pipelines) continue;\n        storage_write_request_cond_.wait(lock);\n        continue;\n      }")
    edit(root, "src/graphics/vulkan/pipeline_cache.cpp", "  auto shader_storage_file_path =\n      shader_storage_shareable_root / fmt::format(\"{:08X}.xsh\", title_id);", "  auto shader_storage_file_path =\n      shader_storage_shareable_root / fmt::format(\"{:08X}.xsh\", title_id);\n  REXGPU_INFO(\"Wolverine shader storage files: shader={} pipeline={}\",\n              rex::path_to_utf8(shader_storage_file_path),\n              rex::path_to_utf8(pipeline_storage_file_path));")
    edit(root, "include/rex/graphics/pipeline/shader/spirv_translator.h", "static constexpr uint32_t kVersion = 12;", "static constexpr uint32_t kVersion = 13;")
    print("Wolverine lifecycle, thermal governor, bounded errors, single log and stacked filter fix applied")

if __name__ == "__main__":
    main()
