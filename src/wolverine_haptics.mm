#import <CoreHaptics/CoreHaptics.h>
#import <Foundation/Foundation.h>
#include <dispatch/dispatch.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <deque>
#include <mutex>
#include <rex/logging.h>

namespace {
using Clock = std::chrono::steady_clock;
struct Command { uint32_t value; int64_t timestamp_us; };
std::mutex commands_mutex;
std::deque<Command> commands;
uint32_t last_queued = 0;
bool last_queued_valid = false;
bool scheduled = false;
std::atomic<bool> foreground{true};
// Callbacks can invalidate players before their cleanup reaches Queue().
std::atomic<uint64_t> invalidated{0};
CHHapticEngine* engine = nil;
id<CHHapticAdvancedPatternPlayer> continuous = nil;
id<CHHapticPatternPlayer> impacts[6] = {nil,nil,nil,nil,nil,nil};
bool playing = false, unsupported = false;
uint32_t applied = 0;
uint64_t generation = 0;
int64_t last_failure_us = -10000000, last_impact_us = -1000000;
uint64_t event_count = 0, delay_total_us = 0, delay_max_us = 0;
int64_t last_report_us = 0;
int64_t NowUs() {
  return std::chrono::duration_cast<std::chrono::microseconds>(
      Clock::now().time_since_epoch()).count();
}
dispatch_queue_t Queue() {
  static dispatch_queue_t q = dispatch_queue_create_with_target(
      "com.joaovegeto.xowue2ios.haptics", DISPATCH_QUEUE_SERIAL,
      dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0));
  return q;
}
void Invalidate(uint64_t token) {
  auto old = invalidated.load();
  while (old < token && !invalidated.compare_exchange_weak(old,token)) {}
}
// Queue only. Detach stale players without sending stopAtTime to any of
// them: CHHapticEngine asserts self.running even for an idle impact player.
void Reset(bool stop_engine) {
  const bool live = generation > invalidated.load();
  ++generation;
  playing = false;
  applied = 0;
  last_impact_us = -1000000;
  {
    std::lock_guard lock(commands_mutex);
    commands.clear();
    last_queued_valid = false;
  }
  CHHapticEngine* retired = engine;
  engine = nil;
  continuous = nil;
  for (auto& player : impacts) player = nil;
  if (stop_engine && live && retired) {
    @try {
      [retired stopWithCompletionHandler:nil];
    } @catch (NSException* exception) {
      REXLOG_WARN("Wolverine haptics: shutdown interrupted {}", exception.name.UTF8String);
    }
  }
}
void StopContinuous() {
  if (playing && continuous && generation > invalidated.load()) {
    NSError* error = nil;
    if (![continuous stopAtTime:CHHapticTimeImmediate error:&error]) {
      Reset(true);
      return;
    }
  }
  playing = false;
  applied = 0;
}
void ReportError(const char* stage, NSError* error) {
  const auto now = NowUs();
  if (now - last_failure_us >= 1000000)
    REXLOG_WARN("Wolverine haptics: {} failed code={}", stage, error ? long(error.code) : 0L);
  last_failure_us = now;
  Reset(true);
}
CHHapticPattern* Pattern(bool transient, float intensity, float sharpness, NSError** error) {
  auto* a = [[CHHapticEventParameter alloc]
      initWithParameterID:CHHapticEventParameterIDHapticIntensity value:intensity];
  auto* b = [[CHHapticEventParameter alloc]
      initWithParameterID:CHHapticEventParameterIDHapticSharpness value:sharpness];
  CHHapticEvent* event;
  if (transient)
    event = [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticTransient
        parameters:@[a,b] relativeTime:0];
  else
    event = [[CHHapticEvent alloc] initWithEventType:CHHapticEventTypeHapticContinuous
        parameters:@[a,b] relativeTime:0 duration:1.0];
  return [[CHHapticPattern alloc] initWithEvents:@[event] parameters:@[] error:error];
}
bool Prepare() {
  if (!foreground.load() || unsupported) return false;
  if (engine && generation <= invalidated.load()) Reset(false);
  if (engine && continuous) return true;
  if (NowUs() - last_failure_us < 1000000) return false;
  if (![CHHapticEngine capabilitiesForHardware].supportsHaptics) {
    unsupported = true;
    REXLOG_WARN("Wolverine haptics: iPhone hardware unsupported");
    return false;
  }
  NSError* error = nil;
  engine = [[CHHapticEngine alloc] initAndReturnError:&error];
  if (!engine) { ReportError("engine", error); return false; }
  engine.playsHapticsOnly = YES;
  engine.autoShutdownEnabled = NO;
  const auto token = ++generation;
  engine.resetHandler = ^{
    Invalidate(token);
    dispatch_async(Queue(), ^{
      if (generation == token) Reset(false);
    });
  };
  engine.stoppedHandler = ^(CHHapticEngineStoppedReason reason) {
    Invalidate(token);
    dispatch_async(Queue(), ^{
      if (generation == token) {
        REXLOG_INFO("Wolverine haptics: engine stopped reason={}", int(reason));
        Reset(false);
      }
    });
  };
  if (![engine startAndReturnError:&error]) { ReportError("start", error); return false; }
  CHHapticPattern* bed = Pattern(false, 1.0f, 0.3f, &error);
  if (!bed) { ReportError("continuous pattern", error); return false; }
  continuous = [engine createAdvancedPlayerWithPattern:bed error:&error];
  if (!continuous) { ReportError("continuous player", error); return false; }
  continuous.loopEnabled = YES;
  continuous.loopEnd = 1.0;
  // Two textures: heavy/soft low motor and sharp high motor. Each has
  // three strength steps, avoiding a sharp full-strength click on soft rumble.
  const float levels[] = {0.22f,0.48f,0.83f};
  for (int n=0;n<6;++n) {
    CHHapticPattern* pattern = Pattern(true, levels[n % 3], n < 3 ? 0.22f : 0.76f, &error);
    if (!pattern) { ReportError("impact pattern", error); return false; }
    impacts[n] = [engine createPlayerWithPattern:pattern error:&error];
    if (!impacts[n]) { ReportError("impact player", error); return false; }
  }
  REXLOG_INFO("Wolverine haptics: engine and seven players prepared");
  return true;
}
void Apply(Command command) {
  const uint32_t value = command.value;
  if (!foreground.load() || !value) { StopContinuous(); return; }
  if (!Prepare() || generation <= invalidated.load()) {
    std::lock_guard lock(commands_mutex);
    if (value == last_queued) last_queued_valid = false;
    return;
  }
  const float low = float(value & 0xffffu) / 65535.0f;
  const float high = float(value >> 16) / 65535.0f;
  const float old_low = float(applied & 0xffffu) / 65535.0f;
  const float old_high = float(applied >> 16) / 65535.0f;
  const auto now = NowUs();
  // Sharp transients represent sudden motor changes; the continuous bed
  // tracks the original motors and remains active until the game sends zero.
  const float high_rise = high - old_high;
  const float low_rise = low - old_low;
  if ((high_rise >= 0.13f || low_rise >= 0.25f) &&
      now - last_impact_us >= 28000) {
    const float magnitude = std::max(high_rise, low_rise);
    const int tier = (high_rise >= low_rise ? 3 : 0) +
                     (magnitude > 0.68f ? 2 : magnitude > 0.32f ? 1 : 0);
    NSError* error = nil;
    if (![impacts[tier] startAtTime:CHHapticTimeImmediate error:&error]) {
      ReportError("impact", error); return;
    }
    last_impact_us = now;
  }
  // Preserve low-amplitude effects and avoid early saturation when both
  // motors run. Sharpness is driven by the ratio, not only absolute strength.
  const float intensity = std::clamp(std::sqrt(0.70f*low*low + 0.30f*high*high) +
      0.15f*std::max(low,high), 0.0f, 1.0f);
  const float sharpness = std::clamp((high - low) / std::max(0.1f, high + low) *
      0.43f + 0.12f, -0.3f, 0.7f);
  NSError* error = nil;
  if (!playing) {
    if (![continuous startAtTime:CHHapticTimeImmediate error:&error]) {
      ReportError("continuous start", error); return;
    }
    playing = true;
  }
  auto* i = [[CHHapticDynamicParameter alloc]
      initWithParameterID:CHHapticDynamicParameterIDHapticIntensityControl value:intensity relativeTime:0];
  auto* s = [[CHHapticDynamicParameter alloc]
      initWithParameterID:CHHapticDynamicParameterIDHapticSharpnessControl value:sharpness relativeTime:0];
  if (![continuous sendParameters:@[i,s] atTime:CHHapticTimeImmediate error:&error]) {
    ReportError("continuous update", error); return;
  }
  applied = value;
  uint64_t delay = uint64_t(std::max<int64_t>(0, NowUs()-command.timestamp_us));
  ++event_count; delay_total_us += delay; delay_max_us = std::max(delay_max_us, delay);
  if (now-last_report_us >= 5000000) {
    REXLOG_INFO("Wolverine haptics timing: events={} dispatch_apply_avg_us={} max_us={}",
                event_count, delay_total_us/event_count, delay_max_us);
    event_count=delay_total_us=delay_max_us=0;
    last_report_us=now;
  }
}
void Drain() {
  @autoreleasepool {
    while (true) {
      Command c;
      {
        std::lock_guard lock(commands_mutex);
        if (commands.empty()) { scheduled = false; return; }
        c=commands.front(); commands.pop_front();
      }
      if (!foreground.load()) continue;
      // A system interruption can land between the generation check and
      // the next Core Haptics message. Limit recovery to this optional path.
      @try {
        Apply(c);
      } @catch (NSException* exception) {
        REXLOG_WARN("Wolverine haptics: effect discarded {}", exception.name.UTF8String);
        last_failure_us = NowUs();
        Reset(true);
      }
    }
  }
}
}
extern "C" void xowue2ios_phone_rumble(uint16_t left, uint16_t right) {
  if (!foreground.load()) return;
  uint32_t value = uint32_t(left) | (uint32_t(right)<<16);
  bool kick = false;
  {
    std::lock_guard lock(commands_mutex);
    if (last_queued_valid && last_queued == value) return;
    last_queued = value;
    last_queued_valid = true;
    if (commands.size() >= 64) commands.pop_front();
    commands.push_back({value,NowUs()});
    if (!scheduled) { scheduled=true; kick=true; }
  }
  if (kick) dispatch_async(Queue(), ^{ Drain(); });
}
extern "C" void xowue2ios_haptics_active(bool active) {
  foreground.store(active);
  if (!active) {
    {
      std::lock_guard lock(commands_mutex);
      commands.clear(); last_queued=0; last_queued_valid=false;
    }
    dispatch_async(Queue(), ^{ @autoreleasepool { Reset(true); } });
  }
}
