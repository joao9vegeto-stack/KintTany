#import <QuartzCore/QuartzCore.h>
#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <dispatch/dispatch.h>
#include <rex/logging.h>
#include "wolverine_fps.h"

extern "C" bool xowue2ios_post_paint_event(uint32_t window_id);
namespace {
std::atomic<double> stamp{0.0}, period{0.0};
std::atomic<double> paint_rate{60.0};
std::atomic<bool> paint_clock_active{false};
std::atomic<uint32_t> pending_window{0};
CADisplayLink* g_wolverine_display_link = nil;
// Only accessed on the main thread.
double last_paint_tick = 0.0;
id power_observer=nil, level_observer=nil;
bool enabled_monitor=false;
void LogPower(const char* event) {
  const float battery=UIDevice.currentDevice.batteryLevel;
  REXLOG_INFO("Logan power: event={} low_power={} battery_pct={} thermal={} requested_fps={}",
      event,bool(NSProcessInfo.processInfo.lowPowerModeEnabled),
      battery<0 ? -1 : int(std::lround(battery*100)),
      int(NSProcessInfo.processInfo.thermalState),paint_rate.load());
}
logan::HalfRateClock half_rate;
bool UseHalfRate(double p) {
  return paint_rate.load(std::memory_order_relaxed) == 30.0 && std::abs(p*60.0-1.0)<.025;
}
std::atomic<uint64_t> published{0};
std::atomic<uint64_t> dispatched{0};
}
extern "C" bool xowue2ios_editing_layout();
extern "C" bool xowue2ios_sync_enabled();
extern "C" void xowue2ios_new_output() {
  published.fetch_add(1, std::memory_order_release);
}
// Called by the SDL window's original paint request path, from any thread.
// Coalesce only while the native clock is demonstrably alive. No Window*
// is retained, and a stale/background clock falls back to SDL immediately.
extern "C" bool xowue2ios_defer_paint(uint32_t window_id) {
  if (!window_id || !paint_clock_active.load(std::memory_order_acquire)) return false;
  // The presenter and SDL already coalesce queued events. A new game
  // image need not wait for an extra display tick before it can reach FIFO.
  const auto serial = published.load(std::memory_order_acquire);
  if (!UseHalfRate(period.load(std::memory_order_relaxed)) && !xowue2ios_editing_layout() &&
      dispatched.exchange(serial, std::memory_order_acq_rel) != serial) return false;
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
    const bool editing = xowue2ios_editing_layout();
    const double interval = editing ? 1.0 / 60.0 :
        1.0 / std::min(30.0, paint_rate.load(std::memory_order_relaxed));
    // The guest already has a cap. A new mailbox image must be eligible
    // on the very next refresh, even if a HUD-only paint just happened.
    const uint64_t serial = published.load(std::memory_order_acquire);
    const bool paced = !editing && UseHalfRate(p);
    if (!paced) half_rate = {};
    const bool fresh=serial!=dispatched.load(std::memory_order_acquire);
    const bool sync= paced && xowue2ios_sync_enabled();
    const bool due = sync ? half_rate.ShouldPaint(target,p,fresh,last_paint_tick) :
        paced ? half_rate.Due(target,p) :
        ((!editing && serial != dispatched.load(std::memory_order_acquire)) || last_paint_tick == 0.0 ||
         target - last_paint_tick >= interval - p * 0.25);
    if (due) {
      const uint32_t window = pending_window.exchange(0, std::memory_order_acq_rel);
      if (window) {
        if (xowue2ios_post_paint_event(window)) {
          // Leave the next tick available for a real image after HUD-only work.
          if (paced && (!sync || fresh)) half_rate.Sent(target,p);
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
    enabled_monitor=!UIDevice.currentDevice.batteryMonitoringEnabled;
    if(enabled_monitor) UIDevice.currentDevice.batteryMonitoringEnabled=YES;
    auto* center=NSNotificationCenter.defaultCenter;
    power_observer=[center addObserverForName:NSProcessInfoPowerStateDidChangeNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
          half_rate={};
          last_paint_tick=0;
          LogPower("change");
        }];
    level_observer=[center addObserverForName:UIDeviceBatteryLevelDidChangeNotification
        object:nil queue:NSOperationQueue.mainQueue usingBlock:^(NSNotification*) {
          LogPower("battery");
        }];
    LogPower("startup");
    WolverineDisplayClock* target = [[WolverineDisplayClock alloc] init];
    g_wolverine_display_link = [CADisplayLink displayLinkWithTarget:target selector:@selector(tick:)];
    g_wolverine_display_link.preferredFrameRateRange = CAFrameRateRangeMake(60,60,60);
    last_paint_tick = 0.0;
    half_rate = {};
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
    if(power_observer) [NSNotificationCenter.defaultCenter removeObserver:power_observer];
    if(level_observer) [NSNotificationCenter.defaultCenter removeObserver:level_observer];
    power_observer=level_observer=nil;
    if(enabled_monitor) UIDevice.currentDevice.batteryMonitoringEnabled=NO;
    enabled_monitor=false;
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

#include "wolverine_preload.h"
namespace {
logan::Preload replay;
std::atomic<uint64_t> scan_files{0},scan_done{0},scan_found{0};
std::atomic<bool> awaiting_first_swap{false};
UIView* startup_view = nil;
UILabel *phase_label = nil, *count_label = nil, *percent_label = nil;
UIProgressView* bar = nil;
NSTimer* loading_timer = nil;

void RefreshLoading() {
  const uint64_t packages=scan_files.load();
  if(packages) {
    const uint64_t completed=scan_done.load();
    const unsigned pct=replay.Percent(completed,packages);
    phase_label.text=@"Buscando shaders nos arquivos do jogo";
    count_label.text=[NSString stringWithFormat:@"%llu de %llu pacotes  ·  %llu shaders únicos",
        (unsigned long long)completed,(unsigned long long)packages,(unsigned long long)scan_found.load()];
    percent_label.text=[NSString stringWithFormat:@"%u%%",pct];
    bar.progress=pct*.01f;
    return;
  }
  const auto phase = replay.phase.load();
  const uint64_t total = replay.total.load(), done = replay.completed.load();
  const uint64_t failed = replay.failed.load();
  const unsigned pct = replay.Percent(done,total);
  percent_label.text = [NSString stringWithFormat:@"%u%%",pct];
  bar.progress = pct * .01f;
  phase_label.text = @"Lendo o cache gráfico";
  count_label.text = @"Verificando os arquivos da sessão";
  if (phase == replay.Translating) {
    phase_label.text = @"Traduzindo shaders para Vulkan";
    const unsigned translated=replay.Percent(replay.translated.load(),replay.shaders.load());
    percent_label.text=[NSString stringWithFormat:@"%u%%",translated];
    bar.progress=translated*.01f;
    count_label.text = [NSString stringWithFormat:@"%llu de %llu traduções",
        (unsigned long long)replay.translated.load(),(unsigned long long)replay.shaders.load()];
  } else if (phase >= replay.Creating) {
    phase_label.text = phase == replay.Creating ? @"Preparando pipelines conhecidos" :
                       phase == replay.Saving ? @"Salvando o cache gráfico" :
                       @"Aguardando o primeiro quadro";
    count_label.text = total ? [NSString stringWithFormat:@"%llu de %llu pipelines processados",
        (unsigned long long)done,(unsigned long long)total] : @"Primeira execução sem pipelines em cache";
    if (failed) count_label.text = [count_label.text stringByAppendingFormat:@"  ·  %llu falhas",(unsigned long long)failed];
    if (!total && phase >= replay.Creating) percent_label.text = @"—";
  }
}
}
extern "C" void xowue2ios_scan_status(uint64_t done,uint64_t files,uint64_t found) {
  scan_done.store(done);
  scan_found.store(found);
  scan_files.store(files);
}
extern "C" uint64_t xowue2ios_prepared_pipelines() {
  const auto done=replay.completed.load(), failed=replay.failed.load();
  return done>=failed ? done-failed : 0;
}
extern "C" void xowue2ios_replay_stage(unsigned phase, uint64_t count) {
  if (phase == replay.Translating) replay.shaders.store(count);
  if (phase == replay.Creating) replay.total.store(count);
  replay.phase.store(phase);
}
extern "C" void xowue2ios_replay_item(bool pipeline, bool success) {
  if (pipeline) replay.FinishPipeline(success);
  else replay.translated.fetch_add(1);
}
extern "C" void xowue2ios_loading_begin() {
  replay.Begin();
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
    [loading_timer invalidate];
    [startup_view removeFromSuperview];
    UIView* cover = [[UIView alloc] initWithFrame:window.bounds];
    startup_view = cover;
    cover.autoresizingMask = UIViewAutoresizingFlexibleWidth | UIViewAutoresizingFlexibleHeight;
    cover.userInteractionEnabled = NO;
    cover.backgroundColor = [UIColor colorWithRed:.027 green:.055 blue:.086 alpha:1];
    UIImageView* art = [[UIImageView alloc] initWithImage:[UIImage imageNamed:@"Logan.jpg"]];
    art.frame = cover.bounds;
    art.autoresizingMask = cover.autoresizingMask;
    art.contentMode = UIViewContentModeScaleAspectFill;
    art.clipsToBounds = YES;
    art.alpha = .19;
    [cover addSubview:art];
    UIColor* gold = [UIColor colorWithRed:1 green:.76 blue:.38 alpha:1];
    UILabel* title = [UILabel new];
    title.text = @"W O L V E R I N E";
    title.font = [UIFont systemFontOfSize:16 weight:UIFontWeightBlack];
    title.textColor = gold;
    phase_label = [UILabel new];
    phase_label.font = [UIFont systemFontOfSize:22 weight:UIFontWeightBold];
    phase_label.textColor = UIColor.whiteColor;
    count_label = [UILabel new];
    count_label.font = [UIFont monospacedDigitSystemFontOfSize:14 weight:UIFontWeightMedium];
    count_label.textColor = UIColor.whiteColor;
    percent_label = [UILabel new];
    percent_label.textColor = gold;
    percent_label.font = [UIFont monospacedDigitSystemFontOfSize:36 weight:UIFontWeightBold];
    bar = [[UIProgressView alloc] initWithProgressViewStyle:UIProgressViewStyleDefault];
    bar.progressTintColor = gold;
    bar.trackTintColor = [UIColor colorWithWhite:1 alpha:.22];
    UIStackView* stack = [[UIStackView alloc] initWithArrangedSubviews:
        @[title,phase_label,percent_label,bar,count_label]];
    stack.axis = UILayoutConstraintAxisVertical;
    stack.spacing = 12;
    stack.translatesAutoresizingMaskIntoConstraints = NO;
    for (UILabel* l in @[title,phase_label,percent_label,count_label]) {
      l.textAlignment = NSTextAlignmentCenter;
      l.adjustsFontSizeToFitWidth = YES;
      l.minimumScaleFactor = .65;
    }
    [cover addSubview:stack];
    [NSLayoutConstraint activateConstraints:@[
        [stack.centerXAnchor constraintEqualToAnchor:cover.centerXAnchor],
        [stack.centerYAnchor constraintEqualToAnchor:cover.centerYAnchor],
        [stack.widthAnchor constraintEqualToAnchor:cover.safeAreaLayoutGuide.widthAnchor multiplier:.76],
        [bar.heightAnchor constraintEqualToConstant:5]]];
    [window addSubview:cover];
    RefreshLoading();
    __block uint64_t last = 0;
    __block double last_change = CACurrentMediaTime();
    loading_timer = [NSTimer timerWithTimeInterval:.1 repeats:YES block:^(NSTimer* timer) {
      const uint64_t progress = scan_done.load() + replay.translated.load() + replay.completed.load() + replay.phase.load();
      const double now = CACurrentMediaTime();
      if (progress != last || UIApplication.sharedApplication.applicationState != UIApplicationStateActive) {
        last_change = now;
        last = progress;
      }
      if (now - last_change > 90) {
        REXLOG_WARN("Logan startup: no progress for 90 s, stage={} completed={} total={}",
                    replay.phase.load(), replay.completed.load(), replay.total.load());
        // Do not uncover an empty swapchain while the first frame is pending.
        last_change=now;
        return;
      }
      RefreshLoading();
    }];
    [NSRunLoop.mainRunLoop addTimer:loading_timer forMode:NSRunLoopCommonModes];
  });
}
extern "C" void xowue2ios_loading_end() {
  if (!awaiting_first_swap.load(std::memory_order_relaxed) ||
      !awaiting_first_swap.exchange(false)) return;
  REXLOG_INFO("Logan startup: first submitted swap; processed={} failed={}",
              replay.completed.load(),replay.failed.load());
  dispatch_async(dispatch_get_main_queue(), ^{
    [loading_timer invalidate];
    loading_timer = nil;
    RefreshLoading();
    UIView* view = startup_view;
    startup_view = nil;
    [UIView animateWithDuration:.18 animations:^{ view.alpha = 0; }
                     completion:^(BOOL){ [view removeFromSuperview]; }];
    phase_label = count_label = percent_label = nil;
    bar = nil;
  });
}

// Vulkan publishes one increment after a successful present of a new mailbox
// serial. The HUD reads on the UI thread independently of the display rate.
namespace {
std::atomic<uint64_t> presented_images{0};
}
extern "C" void xowue2ios_presented() {
  presented_images.fetch_add(1, std::memory_order_relaxed);
}
extern "C" int xowue2ios_display_fps() {
  static logan::PresentationRate rate;
  return rate.Read(CACurrentMediaTime(), presented_images.load(std::memory_order_relaxed));
}
