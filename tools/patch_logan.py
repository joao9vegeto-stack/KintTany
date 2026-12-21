"""Pinned XOWUE2iOS presentation instrumentation and title-specific swap policy."""
import argparse
from pathlib import Path
import re

def aot(text):
    fn = re.search(r"(?ms)^DEFINE_REX_FUNC\(sub_82B42570\) \{.*?^\}", text)
    if not fn:
        return None
    marker = "xowue2ios_swap_interval()"
    body = fn[0]
    if body.count(marker) == 1:
        return text
    # Only the interval=2 case of this switch. Never replace any timing
    # constants in the clock, movie player or unrelated D3D state.
    pattern = r"(?m)(// li r11,\s*2\s*\n\s*ctx\.r11\.[su]64\s*=\s*)(?:2|0x0*2)[uUlL]*;"
    sites = list(re.finditer(pattern, body))
    if len(sites) != 1 or '13596' not in body or '11860' not in body:
        print("Unrecognized D3D interval signature, leaving original intact",
              len(sites), '13596' in body, '11860' in body)
        return None
    body = re.sub(pattern, lambda m: m[1] + marker + ";", body)
    return text[:fn.start()] + 'extern "C" int xowue2ios_swap_interval();\n' + body + text[fn.end():]

def patch_aot(directory):
    found = []
    for path in sorted(directory.glob("*.cpp")):
        data = path.read_bytes()
        if b"DEFINE_REX_FUNC(sub_82B42570)" not in data:
            continue
        output = aot(data.decode())
        if output is not None:
            found.append((path, output))
    if len(found) != 1:
        raise RuntimeError(f"Expected one validated swap interval site, found {len(found)}")
    path, output = found[0]
    if path.read_text() != output:
        path.write_text(output)
    print("Logan D3D interval verified", path.name)

def patch_sdk(root):
    def replace(path, old, new, count=1):
        file = root / path
        data = file.read_text()
        if data.count(new) == count:
            return
        if data.count(old) != count:
            raise RuntimeError(f"SDK drift {file} expected {count} markers {old[:50]}")
        file.write_text(data.replace(old, new))
    def after(path, old, extra, count=1):
        replace(path, old, old + extra, count)

    after("include/rex/ui/imgui_drawer.h", "  ImGuiIO& GetIO();",
          "\n  ImmediateDrawer* WolverineDrawer() const { return immediate_drawer_; }")
    cp = "src/graphics/command_processor.cpp"
    after(cp, "namespace rex::graphics {", """
#if REX_PLATFORM_IOS
extern "C" void xowue2ios_gpu_progress();
#else
static inline void xowue2ios_gpu_progress() {}
#endif
""")
    after(cp, "trace_writer_.WriteMemoryWrite(CpuToGpu(address), 4);",
          "\n  xowue2ios_gpu_progress();", 2)
    after(cp, "memory_->TranslatePhysical(read_ptr_writeback_ptr_),\n                                       read_ptr_index_);",
          "\n      xowue2ios_gpu_progress();")
    vk = "src/graphics/vulkan/command_processor.cpp"
    after(vk, "      TextureCache::GetConfigDrawResolutionScale(draw_resolution_scale_x, draw_resolution_scale_y);",
          '\n  REXGPU_INFO("Logan draw scale: {}x{} accepted={}", draw_resolution_scale_x, draw_resolution_scale_y, draw_resolution_scale_not_clamped);')
    # SDK caches can include last build's generated sampling blocks.
    for rel, begin, end in (
        (vk, "  struct LoganDrawTime {", "  } logan_draw;"),
        ("src/ui/vulkan/vulkan_presenter.cpp",
         "  if (guest_output_image && (present_result == VK_SUCCESS || present_result == VK_SUBOPTIMAL_KHR)) {\n    using Clock = std::chrono::steady_clock;",
         "      skipped = 0;\n    }\n  }")):
        path = root / rel
        data = path.read_text()
        if rel == vk and "logan_draw{!frame_open_};" in data:
            end = "  } logan_draw{!frame_open_};"
        if begin in data and not ("logan_slow_samples" in data or "logan_editor_gap" in data):
            pos = data.index(begin)
            stop = data.index(end,pos) + len(end)
            path.write_text(data[:pos-1] + data[stop:])
    # Keep phase on small scheduling jitter but never catch up after a hitch.
    replace(vk, "  auto target = next_frame + period;\n  if (target > now) {\n    std::this_thread::sleep_until(target);\n  } else {\n    target = now;\n  }\n  next_frame = target;",
            """  auto target = next_frame + period;
  if (target > now) {
    std::this_thread::sleep_until(target);
  } else if (now - target > period / 10) {
    target = now;
  }
  next_frame = target;""")
    after("include/rex/ui/presenter.h", "  struct GuestOutputProperties {",
          "\n    uint64_t logan_serial = 0;")
    after("src/ui/presenter.cpp", "    guest_output_active_last_refresh_ = true;", """
    // Single producer. Serial is copied with the image under the existing
    // mailbox release/acquire, so a reused slot is not a repeated frame.
    static thread_local uint64_t logan_sequence = 0;
    writable_properties.logan_serial = ++logan_sequence;""")
    after("src/ui/vulkan/vulkan_presenter.cpp", "namespace rex {\nnamespace ui {\nnamespace vulkan {", """
#if REX_PLATFORM_IOS
extern "C" void xowue2ios_presented();
#endif""")
    after("src/ui/vulkan/vulkan_presenter.cpp", 'extern "C" void xowue2ios_presented();\n#endif', """
#if REX_PLATFORM_IOS
extern "C" bool xowue2ios_editing_layout();
extern "C" bool xowue2ios_use_cas();
#endif""")
    # Consume the mailbox as usual so producer ownership and synchronization
    # stay intact. The opaque layout editor needs only the existing UI pass.
    after("src/ui/vulkan/vulkan_presenter.cpp", "  bool swapchain_image_pass_begun = false;", """
#if REX_PLATFORM_IOS
  const bool logan_editor = execute_ui_drawers && xowue2ios_editing_layout();
#else
  constexpr bool logan_editor = false;
#endif""")
    after("src/ui/vulkan/vulkan_presenter.cpp",
          "    // multiple threads can't paint the main target at the same time).\n  }", """
  if (logan_editor) guest_output_image.reset();
#if REX_PLATFORM_IOS && defined(REX_HAS_FIDELITYFX_SDK)
  if (guest_output_image &&
      guest_output_paint_config.GetEffect() == GuestOutputPaintConfig::Effect::kFsr &&
      xowue2ios_use_cas()) {
    guest_output_paint_config.SetEffect(GuestOutputPaintConfig::Effect::kCas);
  }
#endif""")
    after("src/ui/vulkan/vulkan_presenter.cpp",
          "  const auto timing_present_end = TimingNow(timing_on);", """
  static thread_local bool logan_editor_gap = false;
  if (logan_editor) logan_editor_gap = true;
  if (guest_output_image && (present_result == VK_SUCCESS || present_result == VK_SUBOPTIMAL_KHR)) {
    using Clock = std::chrono::steady_clock;
    const auto t = Clock::now();
    static thread_local auto start = t, last_unique = t;
    static thread_local uint64_t last_serial = 0, skipped = 0;
    static thread_local uint32_t fresh = 0, repeats = 0;
    static thread_local double intervals[1024]{};
    if (logan_editor_gap) {
      start = last_unique = t;
      last_serial = skipped = fresh = repeats = 0;
      logan_editor_gap = false;
    }
    const auto id = guest_output_properties.logan_serial;
    if (id != last_serial) {
      if (last_serial && id > last_serial) skipped += id - last_serial - 1;
      last_serial = id;
#if REX_PLATFORM_IOS
      if (id) xowue2ios_presented();
#endif
      intervals[fresh++] = std::chrono::duration<double, std::milli>(t-last_unique).count();
      last_unique = t;
    } else {
      ++repeats;
    }
    const double seconds = std::chrono::duration<double>(t-start).count();
    if (seconds >= 5.0 || fresh == 1024) {
      std::sort(intervals, intervals + fresh);
      REXLOG_INFO("Logan present: unique/s={:.2f} unique={} repeat={} skipped={} p95_ms={:.2f} max_ms={:.2f} guest={}x{} surface={}x{}",
          fresh / seconds, fresh, repeats, skipped, fresh ? intervals[(fresh*95-1)/100] : 0.,
          fresh ? intervals[fresh-1] : 0., guest_output_properties.frontbuffer_width,
          guest_output_properties.frontbuffer_height, paint_context_.swapchain_extent.width,
          paint_context_.swapchain_extent.height);
      start = t;
      fresh = repeats = 0;
      skipped = 0;
    }
  }""")

    # Publish only after the mailbox release. Allow next-vsync dispatch of
    # new content without increasing the rate of HUD-only redraws.
    presenter = "src/ui/presenter.cpp"
    after(presenter, "namespace rex {\nnamespace ui {", """
#if REX_PLATFORM_IOS
extern "C" void xowue2ios_new_output();
#endif""")
    after(presenter, "  // Trigger the presentation on the host.", """
#if REX_PLATFORM_IOS
  if (is_active) xowue2ios_new_output();
#endif""")
    pc = "src/graphics/vulkan/pipeline_cache.cpp"
    after(pc, "void VulkanPipelineCache::EndSubmission() {", """
#if REX_PLATFORM_IOS
  // A quiet sequence may have no new shader writes to wake the storage
  // thread. Reuse its existing flush notification, never serialize here.
  static thread_local unsigned quiet_submissions = 0;
  if (pipeline_storage_file_ && wolverine_driver_cache_dirty_.load(std::memory_order_relaxed) &&
      xowue2ios_light_stream()) {
    if (++quiet_submissions >= 60) {
      quiet_submissions = 0;
      pipeline_storage_file_flush_needed_ = true;
    }
  } else {
    quiet_submissions = 0;
  }
#endif""")
    # Count completed translations and actual work items (after filtering).
    # Workers never touch UIKit. A failed attempt is counted separately.
    after(pc, "namespace rex::graphics::vulkan {", """
#if REX_PLATFORM_IOS
extern "C" void xowue2ios_replay_stage(unsigned, uint64_t);
extern "C" void xowue2ios_replay_item(bool, bool);
#endif""")
    replace(pc, "    auto shader_it = shaders_.find(translation_needed.first);", """#if REX_PLATFORM_IOS
    struct TranslationDone {
      ~TranslationDone() { xowue2ios_replay_item(false, true); }
    } translation_done;
#endif
    auto shader_it = shaders_.find(translation_needed.first);""")
    replace(pc, "  // Translate shader modifications needed for stored pipelines.", """#if REX_PLATFORM_IOS
  xowue2ios_replay_stage(1, shader_translations_needed.size());
#endif
  // Translate shader modifications needed for stored pipelines.""")
    replace(pc, "  if (!pipeline_creations.empty()) {", """#if REX_PLATFORM_IOS
  xowue2ios_replay_stage(2, pipeline_creations.size());
  const auto replay_begin = std::chrono::steady_clock::now();
#endif
  if (!pipeline_creations.empty()) {""")
    replace(pc, "    creation_thread_count = std::min(creation_thread_count, pipeline_creations.size());", """#if REX_PLATFORM_IOS
    // Only expand the launch pool on large inventories. Runtime policy is unchanged.
    if (pipeline_creations.size() >= 256 && creation_thread_count == 2)
      creation_thread_count = std::min<size_t>(4, logical_processor_count);
#endif
    creation_thread_count = std::min(creation_thread_count, pipeline_creations.size());""")
    replace(pc, """        if (EnsurePipelineCreated(pipeline_creations[creation_index])) {
          created_pipeline_count.fetch_add(1);
        }""", """        const bool ok = EnsurePipelineCreated(pipeline_creations[creation_index]);
        if (ok) created_pipeline_count.fetch_add(1);
#if REX_PLATFORM_IOS
        xowue2ios_replay_item(true, ok);
#endif""")
    after(pc, "    REXGPU_INFO(\"Created {} graphics pipelines from Vulkan storage ({} requested)\",\n                created_pipeline_count.load(), pipeline_creations.size());", """
#if REX_PLATFORM_IOS
    const auto cost = std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::steady_clock::now() - replay_begin).count();
    REXGPU_INFO("Logan replay: workers={} elapsed_ms={} failed={}", creation_thread_count,
                cost, pipeline_creations.size() - created_pipeline_count.load());
    // A short session may never reach the quiet-scene checkpoint. Preserve
    // expensive successful driver builds before the first interactive draw.
    if (cost >= 3000 && created_pipeline_count.load() == pipeline_creations.size()) {
      xowue2ios_replay_stage(3, pipeline_creations.size());
      SaveWolverineDriverCache(true);
    }
#endif""")
    replace(pc, "  // If any pipeline descriptions were corrupted (or the whole file has excess",
            """#if REX_PLATFORM_IOS
  xowue2ios_replay_stage(4, pipeline_creations.size());
#endif
  // If any pipeline descriptions were corrupted (or the whole file has excess""")
    # Measure only the draw path. Keep shader translation, descriptors,
    # render targets and draw completion semantics unchanged.
    after(vk, "      rex::perf::CounterId::kDrawStageTotalUs);", """
  struct LoganDrawTime {
    using Clock = std::chrono::steady_clock;
    bool sample;
    Clock::time_point start, mark;
    explicit LoganDrawTime(bool first) {
      static thread_local unsigned draw_index = 0;
      sample = first || (++draw_index % 64 == 0);
      if (sample) start = mark = Clock::now();
    }
    double largest = 0;
    const char* stage = "setup";
    const char* longest = "setup";
    void Next(const char* name) {
      if (!sample) return;
      const auto now = Clock::now();
      const double ms = std::chrono::duration<double, std::milli>(now - mark).count();
      if (ms > largest) { largest = ms; longest = stage; }
      mark = now;
      stage = name;
    }
    ~LoganDrawTime() {
      if (!sample) return;
      Next("done");
      const double total = std::chrono::duration<double, std::milli>(mark - start).count();
      if (total < 40.0) return;
      static thread_local uint64_t logan_slow_samples = 0;
      static thread_local auto next_report = mark;
      ++logan_slow_samples;
      if (mark >= next_report || total >= 120.0) {
        REXGPU_INFO("Logan slow draw: total_ms={:.2f} longest={} stage_ms={:.2f} count={}",
                    total, longest, largest, logan_slow_samples);
        logan_slow_samples = 0;
        next_report = mark + std::chrono::seconds(2);
      }
    }
  } logan_draw{!frame_open_};""")
    for anchor, name in [
        ('    if (!BeginSubmission(true)) {\n      return draw_fail("begin_submission");', "submission"),
        ("      if (!primitive_processor_->Process(primitive_processing_result)) {", "indices"),
        ("    rex::perf::ScopedCounterTimer translate_stage_timer(", "translation"),
        ("    translate_stage_timer.Stop();", "samplers"),
        ("    texture_cache_->RequestTextures(used_texture_mask);", "textures"),
        ("    if (!render_target_cache_->Update(is_rasterization_done, normalized_depth_control,", "targets"),
        ("    if (!pipeline_cache_->ConfigurePipeline(vertex_shader_translation, pixel_shader_translation,", "pipeline"),
        ("    bool pipeline_is_placeholder = false;", "bind"),
        ("  // Ensure vertex buffers are resident.", "buffers_and_draw")]:
        replace(vk, anchor, '    logan_draw.Next("' + name + '");\n' + anchor)

def patch_geometry(root):
    """Keep SDK edits additive so all preceding cached SDK patches still match."""
    dst = root / 'include/rex/graphics/wolverine_geometry.h'
    header = Path(__file__).resolve().parents[1] / 'src/wolverine_geometry.h'
    if not dst.exists() or dst.read_bytes() != header.read_bytes():
        dst.write_bytes(header.read_bytes())

    def after(name, anchor, addition):
        path = root / name
        data = path.read_text()
        if data.count(anchor) != 1:
            raise RuntimeError(f"Geometry anchor drift: {name} {anchor[:64]}")
        if anchor + addition not in data:
            path.write_text(data.replace(anchor, anchor + addition))

    h = 'include/rex/graphics/shared_memory.h'
    sm = 'src/graphics/shared_memory.cpp'
    vk = 'src/graphics/vulkan/command_processor.cpp'
    after(h, '#include <rex/thread/mutex.h>', '\n#include <rex/graphics/wolverine_geometry.h>')
    after(h, '  void InvalidateAllPages();', '''
  void LoganValidateGeometry(uint32_t start, uint32_t length, bool index);
  void LoganGeometryFrame();
  wolverine::GeometryPages logan_geometry_;
  uint64_t logan_fixed_indices_ = 0, logan_geometry_frames_ = 0;''')
    after(sm, '#include <rex/math.h>', '\n#include <rex/hash.h>\n#include <rex/logging.h>')
    after(sm, 'void SharedMemory::InitializeCommon() {',
          '\n  logan_geometry_.Reset(kBufferSize, page_size_log2_);')
    after(sm, 'namespace rex::graphics {', '''
void SharedMemory::LoganGeometryFrame() {
  logan_geometry_.BeginFrame();
  if (++logan_geometry_frames_ % 240 == 0) {
    REXGPU_INFO("Logan geometry: frame={} checked_pages={} stale_vertex_pages={} stale_index_pages={}",
                logan_geometry_frames_, logan_geometry_.checked,
                logan_geometry_.repaired - logan_fixed_indices_, logan_fixed_indices_);
    logan_geometry_.checked = logan_geometry_.repaired = logan_fixed_indices_ = 0;
  }
}

void SharedMemory::LoganValidateGeometry(uint32_t start, uint32_t length, bool index) {
  const auto cpu_mask = [this](uint32_t word) -> uint64_t {
    auto lock = global_critical_region_.Acquire();
    const auto* valid = active_valid_flags_.load(std::memory_order_relaxed);
    return valid ? valid[word] & ~system_page_flags_valid_and_gpu_written_[word] : 0;
  };
  logan_geometry_.Check(start, length, cpu_mask,
      [this](uint32_t address, uint32_t size) {
        return XXH3_64bits(DebugTranslatePhysical(address), size);
      },
      [&](uint32_t page) {
        // A write watch may already have invalidated this page. Never upload
        // CPU bytes over a GPU-owned resolve or invalidate neighbouring pages.
        auto lock = global_critical_region_.Acquire();
        if (!(cpu_mask(page >> 6) & (uint64_t(1) << (page & 63)))) return false;
        MemoryInvalidationCallback(page << page_size_log2_, 1u << page_size_log2_, true);
        if (index) ++logan_fixed_indices_;
        return true;
      });
}
''')
    after('src/graphics/vulkan/shared_memory.cpp', '#include <rex/logging.h>',
          '\n#include <rex/hash.h>')
    after('src/graphics/vulkan/shared_memory.cpp',
          '''      std::memcpy(upload_buffer_mapping,
                  memory().TranslatePhysical(upload_range_start << page_size_log2()),
                  upload_buffer_size);''', '''
      logan_geometry_.Staged(upload_range_start, upload_buffer_mapping,
                             uint32_t(upload_buffer_size), XXH3_64bits);''')
    after('src/graphics/primitive_processor.cpp', '    // Request the index buffer memory.',
          '\n    shared_memory_.LoganValidateGeometry(guest_index_base, guest_index_buffer_needed_bytes, true);')
    after(vk, '            {vfetch_constant.address << 2, vfetch_constant.size << 2};', '''
        shared_memory_->LoganValidateGeometry(vfetch_constant.address << 2,
                                              vfetch_constant.size << 2, false);''')
    after(vk, '    if (REXCVAR_GET(clear_memory_page_state) && shared_memory_) {\n      shared_memory_->SetSystemPageBlocksValidWithGpuDataWritten();\n    }',
          '\n    if (shared_memory_) shared_memory_->LoganGeometryFrame();')


def patch_pacing(root):
    def after(file,anchor,code):
        p=root/file
        s=p.read_text()
        if s.count(anchor+code)==1: return
        if s.count(anchor)!=1: raise RuntimeError('Frame pacing SDK drift: '+anchor)
        p.write_text(s.replace(anchor,anchor+code))
    video="src/kernel/xboxkrnl/xboxkrnl_video.cpp"
    after(video,'#include <rex/ui/flags.h>',"""
#include <rex/platform.h>
#if REX_PLATFORM_IOS
extern "C" void xowue2ios_swap_boundary();
#endif""")
    after(video,'  rex::system::GuestPauseCheckpoint();',"""
#if REX_PLATFORM_IOS
  xowue2ios_swap_boundary();
#endif""")
    vk="src/graphics/vulkan/command_processor.cpp"
    after(vk,'#include <rex/graphics/vulkan/command_processor.h>',"""
extern "C" void xowue2ios_frame_slot_wait(int64_t);""")
    after(vk,'        rex::perf::CounterId::kCpuD3D12BeginSubmissionFenceUs);',"""
#if REX_PLATFORM_IOS
    const bool logan_wait_slot = is_opening_frame && await_submission > submission_completed_;
    const auto logan_before_slot = logan_wait_slot ? std::chrono::steady_clock::now()
                                                  : std::chrono::steady_clock::time_point{};
#endif""")
    after(vk,'    CheckSubmissionFenceAndDeviceLoss(await_submission);',"""
#if REX_PLATFORM_IOS
    if (logan_wait_slot) xowue2ios_frame_slot_wait(std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now()-logan_before_slot).count());
#endif""")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    sdk = parser.parse_args().sdk
    patch_sdk(sdk)
    patch_sdk(sdk)
    patch_pacing(sdk)
    patch_pacing(sdk)
    patch_geometry(sdk)
    patch_geometry(sdk)
    from patch_wolverine_parallel import apply as patch_parallel
    patch_parallel(sdk)
    patch_parallel(sdk)
    from patch_wolverine_discovery import apply as patch_discovery
    patch_discovery(sdk)
    patch_discovery(sdk)
    from patch_wolverine_hud import apply as patch_hud
    patch_hud(sdk)
    patch_hud(sdk)
    print("Logan presentation telemetry, event-driven waits and artwork API verified")
