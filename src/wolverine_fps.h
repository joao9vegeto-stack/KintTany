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
}
