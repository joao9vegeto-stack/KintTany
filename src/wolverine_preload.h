#pragma once
#include <atomic>
#include <cstdint>

namespace logan {
// The worker pool is joined between phases. Only the UI reads snapshots.
struct Preload {
  enum Phase : unsigned { Reading, Translating, Creating, Saving, Ready };
  std::atomic<unsigned> phase{Reading};
  std::atomic<uint64_t> translated{0}, shaders{0}, completed{0}, total{0}, failed{0};

  void Begin() {
    translated = shaders = 0;
    completed = total = failed = 0;
    phase.store(Reading);
  }
  void FinishPipeline(bool success) {
    if (!success) failed.fetch_add(1);
    completed.fetch_add(1);
  }
  static unsigned Percent(uint64_t done, uint64_t count) {
    return count ? (done >= count ? 100 : unsigned(done * 100 / count)) : 0;
  }
};
}
