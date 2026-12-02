#!/usr/bin/env python3
"""Build 61: preserve real touch edges, reduce redundant uniform traffic, sample GPU."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import shutil

def edit(root, relative, old, new):
    p = root / relative
    s = p.read_text(encoding="utf-8")
    if new in s:
        return
    if s.count(old) != 1:
        raise RuntimeError(f"{relative}: expected one Build61 anchor, found {s.count(old)}: {old[:100]}")
    p.write_text(s.replace(old, new, 1), encoding="utf-8")

def migrate_touch_latches(root):
    p = root / "src/input/touch/touch_input_driver.cpp"
    source = p.read_text(encoding="utf-8")
    if "Wolverine touch edge FIFO v2" in source:
        if "g_tap_latches" in source or "consume_tap_latches" in source:
            raise RuntimeError("mixed old/new touch input state")
        return
    if "g_tap_latches" not in source:
        return
    # Remove only the obsolete two-poll latch, preserving the aspect,
    # relative sticks, controller gear hit testing and first-input log.
    old = "TouchVisualState Sample(bool consume_tap_latches = false) {"
    if source.count(old) != 1:
        raise RuntimeError("unexpected legacy touch latch state (1)")
    source = source.replace(old, "TouchVisualState Sample() {")
    old = "// A quick finger tap can begin and end between guest input polls.\n// Keep each discrete button pressed until the next guest sample.\nstd::array<uint8_t, size_t(TouchControlId::kCount)> g_tap_latches{};\n"
    if source.count(old) != 1:
        raise RuntimeError("unexpected legacy touch latch state (2)")
    source = source.replace(old, "")
    old = "            if (e.type == SDL_EVENT_FINGER_UP && f.control >= 0 &&\n                !IsMenuControl(f.control)) {\n              size_t count = 0;\n              const TouchControl* layout = TouchLayout(&count);\n              if (size_t(f.control) < count && !layout[f.control].is_stick) {\n                g_tap_latches[size_t(layout[f.control].id)] = 2;\n              }\n            }\n"
    if source.count(old) != 1:
        raise RuntimeError("unexpected legacy touch latch state (3)")
    source = source.replace(old, "")
    old = "  for (size_t i = 0; i < g_tap_latches.size(); ++i) {\n    if (g_tap_latches[i]) {\n      out.pressed[i] = true;\n      if (consume_tap_latches) --g_tap_latches[i];\n    }\n  }\n"
    if source.count(old) != 1:
        raise RuntimeError("unexpected legacy touch latch state (4)")
    source = source.replace(old, "")
    old = "const TouchVisualState s = Sample(true);"
    if source.count(old) != 1:
        raise RuntimeError("unexpected legacy touch latch state (5)")
    source = source.replace(old, "const TouchVisualState s = Sample();")
    old = "    g_tap_latches.fill(false);\n"
    if source.count(old) != 2:
        raise RuntimeError("unexpected legacy touch latch state (6)")
    source = source.replace(old, "")
    if "g_tap_latches" in source or "consume_tap_latches" in source:
        raise RuntimeError("legacy touch latch migration incomplete")
    p.write_text(source, encoding="utf-8")
    print("Wolverine touch: migrated legacy two-poll latch, preserved aspect and stick fixes")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sdk", required=True, type=Path)
    ap.add_argument("--check-only", action="store_true")
    args = ap.parse_args()
    root = args.sdk.resolve()
    if subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip() != "68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("Unexpected SDK revision")
    if args.check_only:
        # Check the actual restored SDK without modifying it before codegen.
        with tempfile.TemporaryDirectory(prefix="wolverine-input-preflight-") as temp:
            scratch = Path(temp)
            relative_files = ("src/input/touch/touch_input_driver.cpp", "src/graphics/vulkan/command_processor.cpp", "src/ui/presenter.cpp")
            for relative in relative_files:
                destination = scratch / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(root / relative, destination)
            apply(scratch)
            first = {p: (scratch / p).read_bytes() for p in relative_files}
            apply(scratch)
            if any((scratch / p).read_bytes() != data for p, data in first.items()):
                raise RuntimeError("input/performance patch is not idempotent")
            print("Wolverine input/performance preflight: actual SDK anchors and reapply verified")
        return
    apply(root)


def apply(root):
    # Migrate an already-patched Build 61–66 checkout before anchor checks.
    # Fresh SDKs have neither helper; applying twice must be identical.
    p = root / "src/graphics/vulkan/command_processor.cpp"
    source = p.read_text(encoding="utf-8")
    legacy = "bool WolverineInstallConstants(uint32_t* dest, uint32_t* source, uint32_t count) {\n  ++wolverine_constant_writes;\n  if (count <= 64) {\n    alignas(16) std::array<uint32_t,64> snapshot;\n    memory::copy_and_swap(snapshot.data(), source, count);\n    const size_t bytes = size_t(count)*sizeof(uint32_t);\n    if (std::memcmp(dest,snapshot.data(),bytes)==0) {\n      ++wolverine_constant_unchanged;\n      return false;\n    }\n    std::memcpy(dest,snapshot.data(),bytes);\n  } else {\n    memory::copy_and_swap(dest,source,count);\n  }\n  return true;\n}"
    replacement = "bool WolverineInstallConstants(uint32_t* dest, uint32_t* source, uint32_t count) {\n  ++wolverine_constant_writes;\n  const bool changed = wolverine::InstallConstantWords(dest, source, count,\n      [](uint32_t* d, uint32_t* s, uint32_t n) { memory::copy_and_swap(d, s, n); });\n  if (!changed) ++wolverine_constant_unchanged;\n  return changed;\n}"
    if legacy in source:
        if source.count(legacy) != 1 or replacement in source:
            raise RuntimeError("mixed legacy constant installer")
        p.write_text(source.replace(legacy, replacement, 1), encoding="utf-8")
    constant_header = Path(__file__).resolve().parents[1] / "src/wolverine_constant_install.h"
    destination = root / "include/rex/graphics/wolverine_constant_install.h"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(constant_header.read_bytes())
    migrate_touch_latches(root)
    header = Path(__file__).resolve().parents[1] / "src/touch_edge_buffer.h"
    (root / "src/input/touch/wolverine_touch_edges.h").write_bytes(header.read_bytes())
    edit(root, "src/input/touch/touch_input_driver.cpp", "#include <rex/input/touch_input_driver.h>", "#include <rex/input/touch_input_driver.h>\n#include \"wolverine_touch_edges.h\"")
    edit(root, "src/input/touch/touch_input_driver.cpp", "Finger g_fingers[kMaxFingers];", "Finger g_fingers[kMaxFingers];\n// Wolverine touch edge FIFO v2\nstd::array<wolverine::TouchEdges, size_t(TouchControlId::kCount)> g_touch_edges;\nvoid ClearTouchEdgesLocked() {\n  for (auto& f : g_fingers) f = {};\n  for (auto& edge : g_touch_edges) edge.Clear();\n}\nbool IsBufferedControl(TouchControlId id) {\n  return id != TouchControlId::kLeftStick && id != TouchControlId::kRightStick &&\n         id != TouchControlId::kMenu;\n}\nvoid UpdateTouchEdgesLocked(uint64_t now) {\n  std::array<bool,size_t(TouchControlId::kCount)> pressed{};\n  for (const auto& f : g_fingers) {\n    if (f.down && f.control >= 0 && size_t(f.control) < std::size(kLayout))\n      pressed[size_t(kLayout[f.control].id)] = true;\n  }\n  for (size_t i=0;i<pressed.size();++i) {\n    if (IsBufferedControl(static_cast<TouchControlId>(i)))\n      g_touch_edges[i].Push(pressed[i],now);\n  }\n}")
    edit(root, "src/input/touch/touch_input_driver.cpp", "            f = {};\n            break;\n          }\n        }\n        break;\n      }\n      default:\n        break;\n    }\n  }\n  if (fire_menu) {", "            f = {};\n            break;\n          }\n        }\n        break;\n      }\n      default:\n        break;\n    }\n    if (e.type == SDL_EVENT_FINGER_CANCELED) {\n      ClearTouchEdgesLocked();\n    } else if ((e.type == SDL_EVENT_FINGER_DOWN || e.type == SDL_EVENT_FINGER_UP) &&\n               TouchControlsActive()) {\n      UpdateTouchEdgesLocked(SDL_GetTicks());\n    }\n  }\n  if (fire_menu) {")
    edit(root, "src/input/touch/touch_input_driver.cpp", "TouchVisualState Sample() {", "TouchVisualState Sample(bool consume_edges = false) {")
    edit(root, "src/input/touch/touch_input_driver.cpp", "      out.right_y = dy;\n    }\n  }\n  return out;\n}\n\nint16_t ToAxis", "      out.right_y = dy;\n    }\n  }\n  // Only guest XInput polls consume edges. The visual HUD must never drain\n  // the FIFO, regardless of how frequently ImGui paints.\n  if (consume_edges) {\n    const uint64_t now = SDL_GetTicks();\n    for (size_t i=0;i<g_touch_edges.size();++i)\n      if (IsBufferedControl(static_cast<TouchControlId>(i)))\n        out.pressed[i] = g_touch_edges[i].Read(now);\n    static uint64_t report_at = 0, polls = 0, last_poll = 0, max_gap = 0;\n    if (last_poll && now >= last_poll) max_gap = std::max(max_gap, now-last_poll);\n    last_poll=now; ++polls;\n    if (!report_at) report_at=now;\n    if (now-report_at >= 5000) {\n      wolverine::TouchEdges::Stats total{};\n      const auto b=g_touch_edges[size_t(TouchControlId::kB)].stats;\n      for (auto& e : g_touch_edges) {\n        total.down+=e.stats.down; total.up+=e.stats.up;\n        total.delivered_down+=e.stats.delivered_down;\n        total.delivered_up+=e.stats.delivered_up;\n        total.overflow+=e.stats.overflow; total.expired+=e.stats.expired;\n        total.max_delay_ms=std::max(total.max_delay_ms,e.stats.max_delay_ms);\n        e.stats={};\n      }\n      if (total.down || total.up || total.overflow || total.expired)\n        REXLOG_INFO(\"Wolverine touch delivery: down={} up={} delivered_down={} delivered_up={} \"\n                    \"overflow={} expired={} max_delay_ms={} polls={} max_poll_gap_ms={} B_down={} B_delivered_down={}\",\n                    total.down,total.up,total.delivered_down,total.delivered_up,\n                    total.overflow,total.expired,total.max_delay_ms,polls,max_gap,b.down,b.delivered_down);\n      report_at=now; polls=max_gap=0;\n    }\n  }\n  return out;\n}\n\nint16_t ToAxis")
    edit(root, "src/input/touch/touch_input_driver.cpp", "const TouchVisualState s = Sample();", "const TouchVisualState s = Sample(true);")
    edit(root, "src/input/touch/touch_input_driver.cpp", "TouchVisualState GetTouchVisualState() { return Sample(); }", "extern \"C\" void xowue2ios_clear_touch_input() {\n  std::lock_guard<std::mutex> lock(g_mutex);\n  ClearTouchEdgesLocked();\n}\nTouchVisualState GetTouchVisualState() { return Sample(); }")
    edit(root, "src/input/touch/touch_input_driver.cpp", "    for (Finger& f : g_fingers) {\n      f = {};\n    }\n  }\n  g_held_control.store", "    ClearTouchEdgesLocked();\n  }\n  g_held_control.store")
    edit(root, "src/input/touch/touch_input_driver.cpp", "    for (Finger& f : g_fingers) {\n      f = {};\n    }\n  }\n}\n\nTouchInputDriver::TouchInputDriver", "    ClearTouchEdgesLocked();\n  }\n}\n\nTouchInputDriver::TouchInputDriver")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "#include <array>", "#include <array>\n#include <bit>")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "void VulkanCommandProcessor::WriteRegister(uint32_t index, uint32_t value) {\n  CommandProcessor::WriteRegister(index, value);", "namespace {\nthread_local uint64_t wolverine_constant_writes = 0, wolverine_constant_unchanged = 0;\nthread_local uint64_t wolverine_constant_upload_bytes = 0, wolverine_constant_upload_runs = 0;\n// Compare exactly the endian-converted words that will be installed. Read the\n// guest source once, and use a bounded snapshot for small constant writes.\nbool WolverineInstallConstants(uint32_t* dest, uint32_t* source, uint32_t count) {\n  ++wolverine_constant_writes;\n  const bool changed = wolverine::InstallConstantWords(dest, source, count,\n      [](uint32_t* d, uint32_t* s, uint32_t n) { memory::copy_and_swap(d, s, n); });\n  if (!changed) ++wolverine_constant_unchanged;\n  return changed;\n}\n}\n\nvoid VulkanCommandProcessor::WriteRegister(uint32_t index, uint32_t value) {\n  // Always perform the original register write, including its side effects.\n  // Skip only shader-constant invalidation when the exact bits did not change.\n  const bool is_pure_constant =\n      (index >= XE_GPU_REG_SHADER_CONSTANT_000_X && index <= XE_GPU_REG_SHADER_CONSTANT_511_W) ||\n      (index >= XE_GPU_REG_SHADER_CONSTANT_BOOL_000_031 && index <= XE_GPU_REG_SHADER_CONSTANT_LOOP_31);\n  const bool unchanged = is_pure_constant && register_file_->values[index] == value;\n  CommandProcessor::WriteRegister(index, value);\n  if (is_pure_constant) {\n    ++wolverine_constant_writes;\n    if (unchanged) { ++wolverine_constant_unchanged; return; }\n  }")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "      end_index <= XE_GPU_REG_SHADER_CONSTANT_511_W) {\n    memory::copy_and_swap(register_file_->values + start_index, base, num_registers);", "      end_index <= XE_GPU_REG_SHADER_CONSTANT_511_W) {\n    if (!WolverineInstallConstants(register_file_->values + start_index, base, num_registers)) return;")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "      end_index <= XE_GPU_REG_SHADER_CONSTANT_LOOP_31) {\n    memory::copy_and_swap(register_file_->values + start_index, base, num_registers);", "      end_index <= XE_GPU_REG_SHADER_CONSTANT_LOOP_31) {\n    if (!WolverineInstallConstants(register_file_->values + start_index, base, num_registers)) return;")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "        uint64_t float_constant_map_entry = current_float_constant_map_vertex_[i];\n        uint32_t float_constant_index;\n        while (rex::bit_scan_forward(float_constant_map_entry, &float_constant_index)) {\n          float_constant_map_entry &= ~(1ull << float_constant_index);\n          std::memcpy(\n              mapping,\n              &regs[XE_GPU_REG_SHADER_CONSTANT_000_X + (i << 8) + (float_constant_index << 2)],\n              sizeof(float) * 4);\n          mapping += sizeof(float) * 4;\n        }", "        uint64_t float_constant_map_entry = current_float_constant_map_vertex_[i];\n        // Pack consecutive used constants in one exact copy, preserving the\n        // translator's compact uniform-buffer layout.\n        while (float_constant_map_entry) {\n          const uint32_t first = std::countr_zero(float_constant_map_entry);\n          const uint32_t run = std::countr_one(float_constant_map_entry >> first);\n          const size_t bytes = size_t(run) * sizeof(float) * 4;\n          std::memcpy(mapping,\n              &regs[XE_GPU_REG_SHADER_CONSTANT_000_X + (i << 8) + (first << 2)], bytes);\n          mapping += bytes;\n          ++wolverine_constant_upload_runs; wolverine_constant_upload_bytes+=bytes;\n          const uint32_t next = first + run;\n          float_constant_map_entry = next == 64 ? 0 : float_constant_map_entry & (UINT64_MAX << next);\n        }")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "        uint64_t float_constant_map_entry = current_float_constant_map_pixel_[i];\n        uint32_t float_constant_index;\n        while (rex::bit_scan_forward(float_constant_map_entry, &float_constant_index)) {\n          float_constant_map_entry &= ~(1ull << float_constant_index);\n          std::memcpy(\n              mapping,\n              &regs[XE_GPU_REG_SHADER_CONSTANT_256_X + (i << 8) + (float_constant_index << 2)],\n              sizeof(float) * 4);\n          mapping += sizeof(float) * 4;\n        }", "        uint64_t float_constant_map_entry = current_float_constant_map_pixel_[i];\n        // Pack consecutive used constants in one exact copy, preserving the\n        // translator's compact uniform-buffer layout.\n        while (float_constant_map_entry) {\n          const uint32_t first = std::countr_zero(float_constant_map_entry);\n          const uint32_t run = std::countr_one(float_constant_map_entry >> first);\n          const size_t bytes = size_t(run) * sizeof(float) * 4;\n          std::memcpy(mapping,\n              &regs[XE_GPU_REG_SHADER_CONSTANT_256_X + (i << 8) + (first << 2)], bytes);\n          mapping += bytes;\n          ++wolverine_constant_upload_runs; wolverine_constant_upload_bytes+=bytes;\n          const uint32_t next = first + run;\n          float_constant_map_entry = next == 64 ? 0 : float_constant_map_entry & (UINT64_MAX << next);\n        }")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  if (!timestamp_diagnostics_enabled && !presenter_stats_enabled) {\n    return;\n  }", "  const bool wolverine_sample_gpu = REX_PLATFORM_IOS && (frame_current_ % 8 == 0);\n  if (!timestamp_diagnostics_enabled && !presenter_stats_enabled && !wolverine_sample_gpu) {\n    return;\n  }")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  deferred_command_buffer_.CmdVkResetQueryPool(gpu_timestamp_query_pool_, frame.query_base,\n                                               kMaxGpuTimestampQueriesPerFrame);", "  deferred_command_buffer_.CmdVkResetQueryPool(gpu_timestamp_query_pool_, frame.query_base,\n      timestamp_diagnostics_enabled ? kMaxGpuTimestampQueriesPerFrame : 2);")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "  LogGpuClockTelemetry();", "  if (frame_current_ % 120 == 0 && wolverine_constant_writes) {\n    REXGPU_INFO(\"Wolverine constant traffic: frame={} writes={} unchanged={} copied_bytes={} contiguous_runs={}\",\n        frame_current_,wolverine_constant_writes,wolverine_constant_unchanged,\n        wolverine_constant_upload_bytes,wolverine_constant_upload_runs);\n    wolverine_constant_writes=wolverine_constant_unchanged=0;\n    wolverine_constant_upload_bytes=wolverine_constant_upload_runs=0;\n  }\n  LogGpuClockTelemetry();")
    edit(root, "src/ui/presenter.cpp", "REXCVAR_DEFINE_BOOL(host_present_from_non_ui_thread, true, \"UI/Presenter\",", "#if REX_PLATFORM_IOS\nextern \"C\" uint64_t xowue2ios_lifecycle_epoch();\n#endif\nREXCVAR_DEFINE_BOOL(host_present_from_non_ui_thread, true, \"UI/Presenter\",")
    edit(root, "src/ui/presenter.cpp", "      if (s_cad_prev.time_since_epoch().count() != 0) {", "#if REX_PLATFORM_IOS\n      static uint64_t last_epoch = xowue2ios_lifecycle_epoch();\n      const uint64_t epoch = xowue2ios_lifecycle_epoch();\n      if (epoch != last_epoch) {\n        last_epoch = epoch;\n        if (s_cad_prev.time_since_epoch().count() != 0) {\n          REXLOG_INFO(\"Wolverine cadence: excluded suspended interval_ms={:.2f}\",\n              std::chrono::duration<double,std::milli>(cad_now-s_cad_prev).count());\n          s_cad_prev = {};\n        }\n      }\n#endif\n      if (s_cad_prev.time_since_epoch().count() != 0) {")
    edit(root, "src/graphics/vulkan/command_processor.cpp", "#include <bit>", "#include <bit>\n#include <rex/graphics/wolverine_constant_install.h>")
    print("Wolverine touch edges, exact constant reuse for all block sizes, GPU sampling and lifecycle-separated cadence applied")

if __name__ == "__main__":
    main()
