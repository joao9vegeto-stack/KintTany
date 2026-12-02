#import <CoreHaptics/CoreHaptics.h>
#import <Foundation/Foundation.h>
#include <dispatch/dispatch.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <rex/logging.h>

namespace {
using Clock = std::chrono::steady_clock;
std::atomic<uint32_t> desired{0};
std::atomic<int64_t> last_command_ms{0};
std::atomic<bool> foreground{true}, scheduled{false};
CHHapticEngine* engine = nil;
id<CHHapticAdvancedPatternPlayer> player = nil;
uint32_t applied = 0;
int64_t last_failure_ms = -10000;
bool unsupported = false;
int64_t NowMs() {
  return std::chrono::duration_cast<std::chrono::milliseconds>(
      Clock::now().time_since_epoch()).count();
}
dispatch_queue_t Queue() {
  static dispatch_queue_t queue = dispatch_queue_create(
      "com.joaovegeto.xowue2ios.haptics", DISPATCH_QUEUE_SERIAL);
  return queue;
}
void Stop() {
  if (player) [player stopAtTime:CHHapticTimeImmediate error:nullptr];
  player = nil;
  applied = 0;
}
void ReportError(const char* stage, NSError* error) {
  const auto now = NowMs();
  if (now - last_failure_ms >= 2000) {
    REXLOG_WARN("Wolverine iPhone haptics: {} failed code={}", stage,
                error ? long(error.code) : 0L);
    last_failure_ms = now;
  }
  Stop();
  engine = nil;
}
bool Start() {
  if (unsupported || !foreground.load()) return false;
  NSError* error = nil;
  if (!engine) {
    if (![CHHapticEngine capabilitiesForHardware].supportsHaptics) {
      unsupported = true;
      REXLOG_WARN("Wolverine iPhone haptics: hardware reports unsupported");
      return false;
    }
    engine = [[CHHapticEngine alloc] initAndReturnError:&error];
    if (!engine) { ReportError("engine", error); return false; }
    engine.playsHapticsOnly = YES;
    engine.autoShutdownEnabled = YES;
    engine.resetHandler = ^{
      dispatch_async(Queue(), ^{ Stop(); engine = nil; });
    };
  }
  if (![engine startAndReturnError:&error]) {
    ReportError("start", error); return false;
  }
  CHHapticEventParameter* intensity = [[CHHapticEventParameter alloc]
      initWithParameterID:CHHapticEventParameterIDHapticIntensity value:1.0f];
  CHHapticEventParameter* sharpness = [[CHHapticEventParameter alloc]
      initWithParameterID:CHHapticEventParameterIDHapticSharpness value:0.5f];
  CHHapticEvent* event = [[CHHapticEvent alloc]
      initWithEventType:CHHapticEventTypeHapticContinuous
      parameters:@[intensity, sharpness] relativeTime:0 duration:0.5];
  CHHapticPattern* pattern = [[CHHapticPattern alloc]
      initWithEvents:@[event] parameters:@[] error:&error];
  if (!pattern) { ReportError("pattern", error); return false; }
  player = [engine createAdvancedPlayerWithPattern:pattern error:&error];
  if (!player) { ReportError("player", error); return false; }
  player.loopEnabled = YES;
  player.loopEnd = 0.5;
  if (![player startAtTime:CHHapticTimeImmediate error:&error]) {
    ReportError("play", error); return false;
  }
  applied = 0;
  static bool reported = false;
  if (!reported) {
    reported = true;
    REXLOG_INFO("Wolverine iPhone haptics: Core Haptics player active");
  }
  return true;
}
void Apply(uint32_t value) {
  if (!player && !Start()) return;
  if (applied == value) return;
  const float low = float(value & 0xFFFFu) / 65535.0f;
  const float high = float(value >> 16) / 65535.0f;
  const float intensity = std::max(low, high);
  const float sharpness = std::clamp(0.65f * (high - low), -0.5f, 0.5f);
  CHHapticDynamicParameter* i = [[CHHapticDynamicParameter alloc]
      initWithParameterID:CHHapticDynamicParameterIDHapticIntensityControl
      value:intensity relativeTime:0];
  CHHapticDynamicParameter* s = [[CHHapticDynamicParameter alloc]
      initWithParameterID:CHHapticDynamicParameterIDHapticSharpnessControl
      value:sharpness relativeTime:0];
  NSError* error = nil;
  if (![player sendParameters:@[i,s] atTime:CHHapticTimeImmediate error:&error]) {
    ReportError("parameters", error); return;
  }
  applied = value;
}
void Pump();
void Kick() {
  if (!scheduled.exchange(true, std::memory_order_acq_rel))
    dispatch_async(Queue(), ^{ Pump(); });
}
void Pump() {
  @autoreleasepool {
    const auto now = NowMs();
    uint32_t value = desired.load(std::memory_order_acquire);
    if (!foreground.load() || now - last_command_ms.load() > 350) value = 0;
    if (value && !unsupported) {
      if (now - last_failure_ms >= 2000) Apply(value);
      dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 25 * NSEC_PER_MSEC),
                     Queue(), ^{ Pump(); });
      return;
    }
    Stop();
    scheduled.store(false, std::memory_order_release);
    if (!unsupported && foreground.load() && desired.load() &&
        NowMs() - last_command_ms.load() <= 350) Kick();
  }
}
}
extern "C" void xowue2ios_phone_rumble(uint16_t left, uint16_t right) {
  if (!foreground.load(std::memory_order_relaxed)) left = right = 0;
  const uint32_t value = uint32_t(left) | (uint32_t(right) << 16);
  last_command_ms.store(NowMs(), std::memory_order_relaxed);
  const auto previous = desired.exchange(value, std::memory_order_acq_rel);
  if (value || previous) Kick();
}
extern "C" void xowue2ios_haptics_active(bool active) {
  foreground.store(active, std::memory_order_release);
  if (!active) { desired.store(0, std::memory_order_release); Kick(); }
}
