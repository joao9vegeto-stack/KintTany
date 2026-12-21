#pragma once
#include <algorithm>
#include <cstdint>

namespace logan {
constexpr int Scene(int setting) {
  switch (setting) {
    case 0: case 67: case 75: case 85: case 90: return setting;
    default: return 100;
  }
}
constexpr int Interval(int fps) {
  return fps >= 120 ? 0 : fps >= 60 ? 1 : 2;
}
constexpr double Rate(double engine, int limit) {
  // Preserve zero (unrestricted), cinematic rates, slow motion and custom caps.
  if ((engine == 30. || engine == 60.) && limit > engine) return limit;
  return engine;
}
// Input is wall time between consecutive submissions, including the previous
// pacing wait. Reject movies and loading. Avoid responding to a single hitch.
// Timer arithmetic for D3D's 32-bit millisecond watchdog. Normal rollover
// yields a small positive unsigned delta. A backwards jump is distinguishable
// from a legitimate 5s stall, including a stall spanning 0xffffffff.
struct Watch {
  uint32_t block=0, token=0, fence=0;
  int64_t start=0;
  bool corrected=false;
  void Observe(uint32_t address,uint32_t serial,uint32_t progress,int64_t ms) {
    if(block!=address || token!=serial || fence!=progress) {
      block=address; token=serial; fence=progress; start=ms; corrected=false;
    }
  }
  bool Rebase(uint32_t now,uint32_t previous,int64_t ms) {
    if(corrected || ms<start || ms-start>=5000) return false;
    // A new blocker may be created before the thread receives its first
    // scheduler stamp. When that stamp arrives, subtracting zero measures
    // process uptime instead of the current fence wait (build 82: 72358 vs 12).
    const bool unset = previous==0 && now>=5000;
    if(!unset && now-previous<0x80000000u) return false;
    corrected=true;
    return true;
  }
};

// An absolute production grid. Never repay a multi-frame stall with a burst.
// Retain small wake-up errors instead of adding them to every subsequent frame.
struct ProducerClock {
  int rate=0;
  uint64_t generation=0;
  int64_t deadline=0;
  int64_t Next(int64_t now,int fps,uint64_t epoch) {
    if(fps<1 || rate!=fps || generation!=epoch || !deadline || now<deadline-100000000) {
      generation=epoch;
      rate=fps;
      deadline=now;
      return now;
    }
    const int64_t period=(1000000000LL+fps/2)/fps;
    deadline+=period;
    if(now-deadline>period/4 || deadline-now>period) deadline=now;
    return std::max(now,deadline);
  }
};

struct Governor {
  int percent = 100, target = 0, samples = 0, late = 0, good = 0, blocked = 0;
  double window_ms = 0;
  void ClearWindow() { samples = late = blocked = 0; window_ms = 0; }
  int Sample(double ms, int fps, int heat, uint64_t draws, double fence_ms=0) {
    if (target != fps || ms > 150 || ms < 1 || draws < 40 || fps < 20) {
      target = fps;
      ClearWindow();
      good = 0;
      return percent;
    }
    if (ms > 1100. / fps) ++late;
    if (fence_ms*fps > 250.) ++blocked;
    // Time the actual scene. Counting target frames alone delayed a decision
    // by 10s at 24 fps with a requested 120. Keep the minimum sample count
    // and reject movies, pauses and isolated hitches as before.
    window_ms += ms;
    ++samples;
    // Repeated frame-slot waits indicate actual GPU backpressure. Respond
    // after one second and avoid five consecutive UE3 render barriers.
    const bool saturated = samples>=24 && window_ms>=1000. &&
        blocked*4>=samples && window_ms*fps>1030.*samples;
    if (!saturated && (samples < 30 || (window_ms < 2000. && samples < fps * 2))) return percent;
    // Require three clean windows before a raise.
    const int ceiling = heat >= 2 ? 85 : 100;
    // Do not lower image quality for alternating short/long submissions
    // that still sustain the requested rate. Thermal protection is independent.
    const bool over_budget = window_ms * fps > 1020. * samples;
    if (saturated || (late * 5 >= samples && over_budget) || percent > ceiling) {
      percent = std::max(75, percent - (saturated ? 10 : 5));
      good = 0;
    } else if (heat < 2 && !over_budget && blocked*20<=samples &&
               (late*20<=samples || (late*5<=samples && window_ms*fps<=1006.*samples))) {
      // Allow recovery at iOS Fair after four stable windows. Never raise
      // resolution at Serious or Critical.
      if (++good >= (heat==0 ? 3 : 4)) {
        percent = std::min(ceiling, percent + 5);
        good = 0;
      }
    } else {
      good = 0;
    }
    ClearWindow();
    return percent;
  }
};

// Binary filter policy. One overloaded window switches to CAS. Recover
// after three clean windows even at fair (1), never at serious/critical.
struct FilterGovernor {
  Governor timing;
  bool Sample(double ms, int fps, int heat, uint64_t draws) {
    const bool reduce = timing.Sample(ms, fps, heat >= 2 ? heat : 0, draws) < 100;
    timing.percent = reduce ? 95 : 100;
    return reduce;
  }
};
}  // namespace logan
