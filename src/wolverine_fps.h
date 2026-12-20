#pragma once
#include <cstdint>
namespace logan {
// Sample the cumulative number of distinct, successfully queued guest frames.
// Render/UI ticks have no weight. Exclude long pauses across app lifecycle events.
struct PresentationRate {
  double start = -1, previous = -1;
  uint64_t base = 0;
  int fps = -1;
  int Read(double now, uint64_t total) {
    if (start < 0 || now < previous || now - previous > 2.0 || total < base) {
      start = now;
      base = total;
      fps = -1;
    }
    previous = now;
    if (now-start >= 1.0) {
      fps = int(double(total-base)/(now-start)+.5);
      start = now;
      base = total;
    }
    return fps;
  }
};
// At 30 FPS use every other 60 Hz display deadline. Retain the schedule
// across a single late tick without building up debt after a real stall.
struct HalfRateClock {
  double next = 0;
  bool Due(double target, double refresh) const {
    return next == 0 || target + refresh * .25 >= next;
  }
  void Sent(double target, double refresh) {
    if (next == 0 || target - next > refresh * 1.25) next = target;
    next += 2 * refresh;
  }
};
}  // namespace logan
