#import <QuartzCore/QuartzCore.h>
#import <Foundation/Foundation.h>
#include <atomic>
#include <cmath>
#include <dispatch/dispatch.h>
#include <rex/logging.h>

namespace {
std::atomic<double> stamp{0.0}, period{0.0};
CADisplayLink* g_wolverine_display_link = nil;
}
@interface WolverineDisplayClock : NSObject
- (void)tick:(CADisplayLink*)sender;
@end
@implementation WolverineDisplayClock
- (void)tick:(CADisplayLink*)sender {
  const double p = sender.targetTimestamp - sender.timestamp;
  if (p <= 0.0) return;
  period.store(p, std::memory_order_relaxed);
  stamp.store(sender.timestamp, std::memory_order_release);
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
    [g_wolverine_display_link addToRunLoop:NSRunLoop.mainRunLoop forMode:NSRunLoopCommonModes];
    REXLOG_INFO("Wolverine display: requested 60 Hz for 30/60 FPS modes");
  });
}
extern "C" void xowue2ios_display_stop() {
  stamp.store(0.0, std::memory_order_release);
  dispatch_async(dispatch_get_main_queue(), ^{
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
