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
struct Governor {
  int percent = 100, target = 0, samples = 0, late = 0, good = 0;
  void ClearWindow() { samples = late = 0; }
  int Sample(double ms, int fps, int heat, uint64_t draws) {
    if (target != fps || ms > 150 || ms < 1 || draws < 40 || fps < 20) {
      target = fps;
      ClearWindow();
      good = 0;
      return percent;
    }
    if (ms > 1100. / fps) ++late;
    if (++samples < std::max(30, fps * 2)) return percent;
    // One decision per >=2 s. Require three clean windows before a raise.
    const int ceiling = heat >= 2 ? 85 : 100;
    if (late * 5 >= samples || percent > ceiling) {
      percent = std::max(75, percent - 5);
      good = 0;
    } else if (late * 20 <= samples && heat == 0) {
      if (++good == 3) {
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
}  // namespace logan
