#pragma once
#include <array>
#include <cstddef>
#include <cstdint>

namespace wolverine {
// One FIFO per digital control. The output changes only in response to
// physical edges. A short edge remains visible across a 30 Hz game tick.
class TouchEdges {
 public:
  static constexpr uint64_t kDwellMs = 35, kMaxAgeMs = 600;
  static constexpr size_t kCapacity = 16;
  struct Stats { uint64_t down=0, up=0, delivered_down=0, delivered_up=0,
                          overflow=0, expired=0, max_delay_ms=0; };
  void Push(bool down, uint64_t now) {
    if (physical_ == down) return;
    physical_ = down;
    if (down) ++stats.down; else ++stats.up;
    if (count_ == kCapacity) {
      ++stats.overflow;
      // Drop obsolete backlog instead of leaving a stuck key. Keep final
      // physical state; never synthesize extra presses.
      head_=count_=0;
      if (reported_ == physical_) return;
    }
    queue_[(head_+count_) % kCapacity] = {down,now};
    ++count_;
  }
  bool Read(uint64_t now) {
    if (count_ && now >= queue_[head_].ms &&
        now - queue_[head_].ms > kMaxAgeMs) {
      ++stats.expired;
      head_=count_=0;
      reported_=physical_;
      next_=now+kDwellMs;
      return reported_;
    }
    if (count_ && now >= next_) {
      const auto edge = queue_[head_];
      head_=(head_+1)%kCapacity; --count_;
      if (edge.down != reported_) {
        reported_=edge.down;
        next_=now+kDwellMs;
        if (reported_) ++stats.delivered_down; else ++stats.delivered_up;
        const uint64_t delay=now>=edge.ms?now-edge.ms:0;
        if (delay>stats.max_delay_ms) stats.max_delay_ms=delay;
      }
    }
    return reported_;
  }
  void Clear() { physical_=reported_=false; head_=count_=0; next_=0; }
  Stats stats{};
 private:
  struct Edge { bool down; uint64_t ms; };
  std::array<Edge,kCapacity> queue_{};
  size_t head_=0,count_=0;
  uint64_t next_=0;
  bool physical_=false,reported_=false;
};
}
