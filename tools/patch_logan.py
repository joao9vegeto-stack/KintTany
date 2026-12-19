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

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    sdk = parser.parse_args().sdk
    patch_sdk(sdk)
    patch_sdk(sdk)
    print("Logan presentation telemetry, event-driven waits and artwork API verified")
