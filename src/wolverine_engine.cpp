// Title-specific game-thread integration. Keep the translated code, its clocks
// and the real GPU completion checks intact. See docs/XEX_INPUT.json.
#include "xowue2ios_init.h"
#include <rex/hook.h>
#include <atomic>
#include <bit>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <string_view>
#include "wolverine_policy.h"

static_assert(std::string_view(XOWUE2IOS_EXPECTED_XEX_SHA256) ==
    "b5afa6ff191194e5cc0a29302878b154baccfa7073868108c5e7416d08b3aa9a");

extern "C" std::atomic<uint64_t> rex_diag_cp_draws;
namespace {
using Clock = std::chrono::steady_clock;
std::atomic<int> mode{100}, automatic{100}, effective{30};
std::atomic<bool> cooperative{false}, boot_complete{false};
std::atomic<uint64_t> completed{0}, naps{0}, wakes{0};
std::atomic<unsigned> waiting{0};
// Only allow a driver snapshot during a sustained low-draw sequence.
// Expire immediately on a new heavy frame or if frames stop arriving.
std::atomic<int64_t> light_until_ms{0};
int64_t SteadyMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
      Clock::now().time_since_epoch()).count();
}
std::mutex wait_mutex;
std::condition_variable progress;
thread_local logan::Watch watchdog;
thread_local uint32_t watch_current=0,watch_previous=0;
thread_local uint64_t watch_epoch=0;
std::atomic<unsigned> corrections{0};
constexpr uint32_t settings = 0x836015DCu;
}

extern "C" void xowue2ios_engine_preferences(int percentage, bool nap, int fps) {
  mode.store(logan::Scene(percentage));
  cooperative.store(nap);
  if (fps > 0) effective.store(fps);
}
extern "C" int xowue2ios_swap_interval() {
  if (!boot_complete.load()) return 2;
  return logan::Interval(effective.load(std::memory_order_relaxed));
}
extern "C" bool xowue2ios_light_stream() {
  return light_until_ms.load(std::memory_order_acquire) > SteadyMs();
}
namespace {
std::atomic<bool> filter_pressure{false};
}
extern "C" bool xowue2ios_filter_pressure() {
  return filter_pressure.load(std::memory_order_relaxed);
}
extern "C" bool xowue2ios_editing_layout();
extern "C" bool xowue2ios_gpu_foreground();
extern "C" uint64_t xowue2ios_lifecycle_epoch();
extern "C" bool xowue2ios_sync_enabled();
namespace {
std::atomic<int64_t> producer_until{0};
std::atomic<uint64_t> producer_calls{0}, producer_us{0};
thread_local double fence_delay_ms=0;
}
extern "C" void xowue2ios_frame_slot_wait(int64_t us) {
  fence_delay_ms+=double(us)/1000.;
}
extern "C" bool xowue2ios_producer_active() {
  return xowue2ios_sync_enabled() && producer_until.load(std::memory_order_acquire)>SteadyMs();
}
// Throttle the producer before it writes its next swap packet. The command
// processor can continue retiring earlier draws, read pointers and fences.
extern "C" void xowue2ios_swap_boundary() {
  static thread_local logan::ProducerClock grid;
  if(!xowue2ios_sync_enabled() || !xowue2ios_gpu_foreground()) {
    grid={};
    producer_until.store(0);
    return;
  }
  const auto now=Clock::now();
  const int fps=effective.load(std::memory_order_relaxed);
  const int64_t ns=std::chrono::duration_cast<std::chrono::nanoseconds>(now.time_since_epoch()).count();
  const auto deadline=grid.Next(ns,fps,xowue2ios_lifecycle_epoch());
  producer_until.store(ns/1000000+250,std::memory_order_release);
  producer_calls.fetch_add(1,std::memory_order_relaxed);
  if(deadline>ns) {
    std::this_thread::sleep_until(now+std::chrono::nanoseconds(deadline-ns));
    producer_us.fetch_add(std::chrono::duration_cast<std::chrono::microseconds>(
        Clock::now()-now).count(),std::memory_order_relaxed);
  }
}
extern "C" void xowue2ios_frame_sample(int fps, int heat) {
  static thread_local logan::FilterGovernor filter;
  static thread_local logan::Governor governor;
  static thread_local auto previous = Clock::now(), report = previous;
  static thread_local uint64_t before = 0;
  const auto now = Clock::now();
  const double wait_ms=fence_delay_ms;
  fence_delay_ms=0;
  static thread_local double worst=0,total_wait=0;
  static thread_local unsigned waits=0;
  total_wait+=wait_ms;
  worst=std::max(worst,wait_ms);
  waits+=wait_ms>=2.;
  const auto count = rex_diag_cp_draws.load(std::memory_order_relaxed);
  const auto draws = count >= before ? count - before : 0;
  // The diagnostic counter is exchanged with zero every 30s.
  static thread_local unsigned light_frames = 0;
  if (count >= before && draws >= 1 && draws <= 4 &&
      now - previous < std::chrono::milliseconds(65) && heat < 2) {
    if (light_frames < 90) ++light_frames;
  } else {
    light_frames = 0;
  }
  light_until_ms.store(light_frames >= 90 ? SteadyMs() + 65 : 0, std::memory_order_release);
  before = count;
  static thread_local unsigned rendered = 0;
  if (draws >= 40 && rendered < 8 && ++rendered == 8) {
    boot_complete.store(true);
    REXLOG_INFO("Logan startup: eight scene submissions reached");
  }
  effective.store(fps, std::memory_order_relaxed);
  // Filter and UE3 scene settings are independent. Ignore layout editing
  // and use the same hitch rejection and three-window recovery for both.
  const double ms = std::chrono::duration<double,std::milli>(now-previous).count();
  const auto scene_draws = xowue2ios_editing_layout() ? 0 : draws;
  filter_pressure.store(filter.Sample(ms, fps, heat, scene_draws), std::memory_order_relaxed);
  if (mode.load() == 0) {
    automatic.store(governor.Sample(ms, fps, heat, scene_draws,wait_ms));
  } else {
    governor = {};
    automatic.store(100);
  }
  previous = now;
  if (now-report >= std::chrono::seconds(10)) {
    report = now;
    REXLOG_INFO("Logan queue: producer_frames={} producer_sleep_ms={} slot_waits_2ms={} slot_sum_ms={:.2f} slot_max_ms={:.2f}",
        producer_calls.exchange(0),producer_us.exchange(0)/1000,waits,total_wait,worst);
    worst=total_wait=0;
    waits=0;
    REXLOG_INFO("Logan pacing: limit={} interval={} scene_option={} auto={} poll_sleeps={} early_wakes={}",
        fps, xowue2ios_swap_interval(), mode.load(), automatic.load(), naps.exchange(0), wakes.exchange(0));
  }
}

// Events only wake waiters. The next original poll decides if its fence is done.
extern "C" void xowue2ios_gpu_progress() {
  completed.fetch_add(1, std::memory_order_seq_cst);
  if (waiting.load(std::memory_order_seq_cst)) {
    std::lock_guard<std::mutex> guard(wait_mutex);
    progress.notify_all();
  }
}
REX_EXTERN(__imp__sub_82B45838);
REX_HOOK_RAW(sub_82B45838) {
  // Verified against the pinned BlockOnFence and spin callback. r3 points
  // to the blocker, +8 is the last observed progress, +12 its clock origin,
  // +16 the requested fence. Never write either fence or force a poll result.
  const uint32_t block=ctx.r3.u32;
  const uint32_t thread=REX_LOAD_U32(ctx.r13.u32+256);
  const auto epoch=completed.load(std::memory_order_acquire);
  if(block && thread) {
    const uint32_t progress_word=REX_LOAD_U32(block+8);
    const uint32_t token=REX_LOAD_U32(block+16);
    const uint32_t stamp=REX_LOAD_U32(thread+88);
    const uint32_t origin=REX_LOAD_U32(block+12);
    const auto ms=SteadyMs();
    watchdog.Observe(block,token,progress_word,ms);
    watch_current=stamp; watch_previous=origin; watch_epoch=epoch;
    if (watchdog.corrected && ms-watchdog.start>=5000 && stamp-origin<5000) {
      // A frozen guest time sample may not extend the original watchdog.
      REX_STORE_U32(block+12,stamp-5000u);
      watchdog.corrected=false;
    } else if (watchdog.Rebase(stamp,origin,ms)) {
      // Preserve elapsed wall time. Only one correction per progress epoch.
      REX_STORE_U32(block+12,stamp-uint32_t(ms-watchdog.start));
      if(corrections.fetch_add(1)<8)
        REXLOG_WARN("Logan watchdog origin repaired: start={} current={} elapsed_ms={}",
                    origin,stamp,ms-watchdog.start);
    }
  }
  static thread_local unsigned spins=0;
  __imp__sub_82B45838(ctx, base);
  if (ctx.r3.u32 != 1 || !cooperative.load(std::memory_order_relaxed)) {
    spins = 0;
    return;
  }
  if (++spins < 12) return;
  spins = 0;
  std::unique_lock<std::mutex> lock(wait_mutex);
  // Publish the waiter BEFORE the epoch recheck. Otherwise a completion
  // between those operations can leave this thread asleep for a full timeout.
  waiting.fetch_add(1);
  if (epoch != completed.load(std::memory_order_seq_cst)) {
    waiting.fetch_sub(1);
    return;
  }
  naps.fetch_add(1, std::memory_order_relaxed);
  if (progress.wait_for(lock, std::chrono::microseconds(100), [epoch] {
        return completed.load(std::memory_order_acquire) != epoch;
      })) wakes.fetch_add(1, std::memory_order_relaxed);
  waiting.fetch_sub(1);
}

// Original diagnostic is preserved, including real watchdog timeouts.
REX_EXTERN(__imp__sub_82B53FA8);
REX_HOOK_RAW(sub_82B53FA8) {
  const auto now=SteadyMs();
  const auto epoch=completed.load();
  REXLOG_WARN("Logan watchdog entry: device={:08X} clock={} origin={} delta={} observed_ms={} progress={} events={}",
              ctx.r3.u32, watch_current, watch_previous, uint32_t(watch_current-watch_previous),
              watchdog.block ? now-watchdog.start : -1, watchdog.fence, epoch-watch_epoch);
  __imp__sub_82B53FA8(ctx,base);
  REXLOG_WARN("Logan watchdog exit: diagnostic_ms={} events={}",SteadyMs()-now,completed.load()-epoch);
}

REX_EXTERN(__imp__sub_82424940);
REX_HOOK_RAW(sub_82424940) {
  __imp__sub_82424940(ctx, base);
  if (!boot_complete.load() || effective.load() <= 30) return;
  const auto value = ctx.f1.f64;
  ctx.f1.f64 = logan::Rate(value, effective.load(std::memory_order_relaxed));
  static std::atomic<int> last{-1};
  if (value != ctx.f1.f64 && last.exchange(int(ctx.f1.f64)) != int(ctx.f1.f64))
    REXLOG_INFO("Logan UE3 rate: {} -> {}", value, ctx.f1.f64);
}

REX_EXTERN(sub_824E7B50);
REX_EXTERN(__imp__sub_831EE170);
REX_HOOK_RAW(sub_831EE170) {
  // Only change ScreenPercentage between frames on the engine thread.
  // Never force the upscale flag, dimensions or a disabled engine path.
  static thread_local int applied = 100;
  if (!boot_complete.load() || (mode.load() == 100 && applied == 100)) {
    __imp__sub_831EE170(ctx, base);
    return;
  }
  static thread_local int frames = 0;
  const auto supported = [&] {
    return REX_LOAD_U32(settings + 408) == 1280 && REX_LOAD_U32(settings + 412) == 720 &&
           REX_LOAD_U32(settings + 544) == 0 && REX_LOAD_U32(settings + 404) == 1;
  };
  const int option = mode.load();
  const int want = option ? option : automatic.load();
  const uint32_t old = REX_LOAD_U32(settings + 400);
  const uint32_t full = std::bit_cast<uint32_t>(100.f);
  const uint32_t goal = std::bit_cast<uint32_t>(float(want));
  if (frames < 180 && ++frames == 180) {
    REXLOG_INFO("Logan scene: supported={} original_or_current={} target={} width={} height={} upscale={} lock={}",
        supported(), std::bit_cast<float>(old), want, REX_LOAD_U32(settings + 408),
        REX_LOAD_U32(settings + 412), REX_LOAD_U32(settings + 404), REX_LOAD_U32(settings + 544));
  }
  if (frames >= 2 && old != goal && supported() &&
      (old == full || old == std::bit_cast<uint32_t>(float(applied)))) {
    // Drain the render thread with the game's own barrier. Do not clobber
    // the upcoming tick's arguments, registers or floating-point state.
    PPCContext scratch = ctx;
    const auto control = ctx.fpscr.getcsr();
    sub_824E7B50(scratch, base);
    ctx.fpscr.setcsr(control);
    if (supported() && REX_LOAD_U32(settings + 400) == old) {
      REX_STORE_U32(settings + 400, goal);
      applied = want;
      REXLOG_INFO("Logan scene: UE3 percentage {} -> {} readback={}",
          std::bit_cast<float>(old), want, std::bit_cast<float>(REX_LOAD_U32(settings + 400)));
    }
  }
  __imp__sub_831EE170(ctx, base);
}
