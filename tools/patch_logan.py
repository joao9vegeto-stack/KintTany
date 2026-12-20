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
    after("src/ui/vulkan/vulkan_presenter.cpp",
          "  const auto timing_present_end = TimingNow(timing_on);", """
  if (guest_output_image && (present_result == VK_SUCCESS || present_result == VK_SUBOPTIMAL_KHR)) {
    using Clock = std::chrono::steady_clock;
    const auto t = Clock::now();
    static thread_local auto start = t, last_unique = t;
    static thread_local uint64_t last_serial = 0, skipped = 0;
    static thread_local uint32_t fresh = 0, repeats = 0;
    static thread_local double intervals[1024]{};
    const auto id = guest_output_properties.logan_serial;
    if (id != last_serial) {
      if (last_serial && id > last_serial) skipped += id - last_serial - 1;
      last_serial = id;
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
    Clock::time_point start = Clock::now(), mark = start;
    double largest = 0;
    const char* stage = "setup";
    const char* longest = "setup";
    void Next(const char* name) {
      const auto now = Clock::now();
      const double ms = std::chrono::duration<double, std::milli>(now - mark).count();
      if (ms > largest) { largest = ms; longest = stage; }
      mark = now;
      stage = name;
    }
    ~LoganDrawTime() {
      Next("done");
      const double total = std::chrono::duration<double, std::milli>(mark - start).count();
      if (total >= 40.0)
        REXGPU_INFO("Logan slow draw: total_ms={:.2f} longest={} stage_ms={:.2f}", total, longest, largest);
    }
  } logan_draw;""")
    for anchor, name in [
        ("    rex::perf::ScopedCounterTimer translate_stage_timer(", "translation"),
        ("    translate_stage_timer.Stop();", "samplers"),
        ("    texture_cache_->RequestTextures(used_texture_mask);", "textures"),
        ("    if (!render_target_cache_->Update(is_rasterization_done, normalized_depth_control,", "targets"),
        ("    if (!pipeline_cache_->ConfigurePipeline(vertex_shader_translation, pixel_shader_translation,", "pipeline"),
        ("    bool pipeline_is_placeholder = false;", "bind"),
        ("  // Ensure vertex buffers are resident.", "buffers_and_draw")]:
        replace(vk, anchor, '    logan_draw.Next("' + name + '");\n' + anchor)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    sdk = parser.parse_args().sdk
    patch_sdk(sdk)
    patch_sdk(sdk)
    print("Logan presentation telemetry, event-driven waits and artwork API verified")
