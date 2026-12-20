#import <QuartzCore/QuartzCore.h>
#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <dispatch/dispatch.h>
#include <rex/logging.h>

extern "C" bool xowue2ios_post_paint_event(uint32_t window_id);
namespace {
std::atomic<double> stamp{0.0}, period{0.0};
std::atomic<double> paint_rate{60.0};
std::atomic<bool> paint_clock_active{false};
std::atomic<uint32_t> pending_window{0};
CADisplayLink* g_wolverine_display_link = nil;
// Only accessed on the main thread.
double last_paint_tick = 0.0;
std::atomic<uint64_t> published{0};
uint64_t dispatched = 0;
}
extern "C" void xowue2ios_new_output() {
  published.fetch_add(1, std::memory_order_release);
}
// Called by the SDL window's original paint request path, from any thread.
// Coalesce only while the native clock is demonstrably alive. No Window*
// is retained, and a stale/background clock falls back to SDL immediately.
extern "C" bool xowue2ios_defer_paint(uint32_t window_id) {
  if (!window_id || !paint_clock_active.load(std::memory_order_acquire)) return false;
  // Build69 forced 60-Hz paints through an additional display-link event.
  // At 60 FPS use the original immediate SDL request path, avoiding a
  // second timing gate on top of FIFO. Retain coalescing only at <=30 FPS.
  if (paint_rate.load(std::memory_order_relaxed) > 30.0) return false;
  const double age = CACurrentMediaTime() - stamp.load(std::memory_order_acquire);
  if (age < 0.0 || age > 0.15) return false;
  uint32_t expected = 0;
  if (!pending_window.compare_exchange_strong(expected, window_id,
                                              std::memory_order_acq_rel) &&
      expected != window_id) return false;
  if (!paint_clock_active.load(std::memory_order_acquire)) {
    expected = window_id;
    pending_window.compare_exchange_strong(expected, 0, std::memory_order_acq_rel);
    return false;
  }
  return true;
}
extern "C" void xowue2ios_display_set_paint_rate(double fps) {
  paint_rate.store(fps >= 1.0 ? std::min(120.0, fps) : 60.0, std::memory_order_relaxed);
}
@interface WolverineDisplayClock : NSObject
- (void)tick:(CADisplayLink*)sender;
@end
@implementation WolverineDisplayClock
- (void)tick:(CADisplayLink*)sender {
  const float requested = paint_rate.load(std::memory_order_relaxed) > 60 ? 120.f : 60.f;
  if (sender.preferredFrameRateRange.maximum != requested) {
    sender.preferredFrameRateRange = CAFrameRateRangeMake(60,requested,requested);
    REXLOG_INFO("Logan display: preferred={} Hz", int(requested));
  }
  const double p = sender.targetTimestamp - sender.timestamp;
  if (p <= 0.0) return;
  period.store(p, std::memory_order_relaxed);
  stamp.store(sender.timestamp, std::memory_order_release);
  // Limit UI and FSR work to the
  // actual effective frame target. Do not redraw the same scene at 60 Hz
  // while the guest is capped at 30. Keep HUD responsive even if guest stalls.
  if (paint_clock_active.load(std::memory_order_acquire)) {
    const double target = sender.targetTimestamp;
    const double interval = 1.0 / paint_rate.load(std::memory_order_relaxed);
    // The guest already has a cap. A new mailbox image must be eligible
    // on the very next refresh, even if a HUD-only paint just happened.
    const uint64_t serial = published.load(std::memory_order_acquire);
    if (serial != dispatched || last_paint_tick == 0.0 ||
        target - last_paint_tick >= interval - p * 0.25) {
      const uint32_t window = pending_window.exchange(0, std::memory_order_acq_rel);
      if (window) {
        if (xowue2ios_post_paint_event(window)) {
          dispatched = serial;
          last_paint_tick = target;
        } else {
          uint32_t expected = 0;
          pending_window.compare_exchange_strong(expected, window, std::memory_order_acq_rel);
        }
      }
    }
  }
  static int last = 0, candidate = 0, samples = 0;
  const int hz = int(std::lround(1.0 / p));
  if (hz != candidate) { candidate = hz; samples = 0; }
  if (++samples == 30 && last != candidate) {
    last = candidate;
    REXLOG_INFO("Wolverine display: measured refresh={} Hz", last);
  }
}
@end
extern "C" void xowue2ios_display_start() {
  dispatch_async(dispatch_get_main_queue(), ^{
    if (g_wolverine_display_link) return;
    WolverineDisplayClock* target = [[WolverineDisplayClock alloc] init];
    g_wolverine_display_link = [CADisplayLink displayLinkWithTarget:target selector:@selector(tick:)];
    g_wolverine_display_link.preferredFrameRateRange = CAFrameRateRangeMake(60,60,60);
    last_paint_tick = 0.0;
    paint_clock_active.store(true, std::memory_order_release);
    [g_wolverine_display_link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
    REXLOG_INFO("Wolverine display: requested 60 Hz for 30/60 FPS modes");
  });
}
extern "C" void xowue2ios_display_stop() {
  paint_clock_active.store(false, std::memory_order_release);
  stamp.store(0.0, std::memory_order_release);
  const uint32_t pending = pending_window.exchange(0, std::memory_order_acq_rel);
  if (pending) xowue2ios_post_paint_event(pending);
  dispatch_async(dispatch_get_main_queue(), ^{
    paint_clock_active.store(false, std::memory_order_release);
    [g_wolverine_display_link invalidate];
    g_wolverine_display_link = nil;
    stamp.store(0.0, std::memory_order_release);
  });
}
// Return time until the next real display refresh, only when the display's
// measured rate matches the guest vblank. Never change guest clock frequency.
extern "C" double xowue2ios_display_phase(double guest_hz) {
  const double t = stamp.load(std::memory_order_acquire);
  const double p = period.load(std::memory_order_relaxed);
  const double age = CACurrentMediaTime() - t;
  if (guest_hz <= 0 || p <= 0 || t <= 0 || age < 0 || age > 0.25 ||
      std::abs(p * guest_hz - 1.0) > 0.10) return -1.0;
  return p - std::fmod(age,p);
}

// UIKit remains visible while the runtime blocks guest startup for cached
// shaders. No polling or graphics commands on the Vulkan worker.
namespace {
std::atomic<bool> awaiting_first_swap{false};
UIView* startup_view = nil;
}
extern "C" void xowue2ios_loading_begin() {
  awaiting_first_swap.store(true);
  dispatch_async(dispatch_get_main_queue(), ^{
    if (!awaiting_first_swap.load()) return;
    UIWindow* window = nil;
    for (UIScene* scene in UIApplication.sharedApplication.connectedScenes) {
      if (![scene isKindOfClass:[UIWindowScene class]] ||
          scene.activationState != UISceneActivationStateForegroundActive) continue;
      window = ((UIWindowScene*)scene).keyWindow;
      if (window) break;
    }
    if (!window) return;
    [startup_view removeFromSuperview];
    UIView* cover = [[UIView alloc] initWithFrame:window.bounds];
    startup_view = cover;
    cover.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    cover.userInteractionEnabled = NO;
    cover.backgroundColor = [UIColor colorWithRed:0.027 green:0.055 blue:0.086 alpha:1];
    UILabel* label = [[UILabel alloc] initWithFrame:cover.bounds];
    label.autoresizingMask = cover.autoresizingMask;
    label.numberOfLines = 0;
    label.textAlignment = NSTextAlignmentCenter;
    label.textColor = [UIColor colorWithRed:1 green:0.76 blue:0.38 alpha:1];
    label.font = [UIFont systemFontOfSize:17 weight:UIFontWeightSemibold];
    label.text = @"W O L V E R I N E\n\nPreparando o jogo e os shaders…";
    [cover addSubview:label];
    [window addSubview:cover];
    // Never let a missing swap leave a permanent overlay.
    __weak UIView* marker = cover;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 60 * NSEC_PER_SEC),
                   dispatch_get_main_queue(), ^{
      if (startup_view && startup_view == marker) {
        [startup_view removeFromSuperview];
        startup_view = nil;
        REXLOG_WARN("Logan startup: no first swap in 60s");
      }
    });
  });
}
extern "C" void xowue2ios_loading_end() {
  if (!awaiting_first_swap.load(std::memory_order_relaxed) ||
      !awaiting_first_swap.exchange(false)) return;
  REXLOG_INFO("Logan startup: first submitted swap");
  dispatch_async(dispatch_get_main_queue(), ^{
    [startup_view removeFromSuperview];
    startup_view = nil;
  });
}
