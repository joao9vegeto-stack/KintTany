#pragma once

#include <algorithm>
#include <bit>
#include <cstdint>
#include <vector>

namespace wolverine {
// Owned by the GPU command thread. Record what was actually staged, not a
// second read from guest memory. Check each referenced page once per frame.
// The existing CPU write callbacks still handle changes between draws.
class GeometryPages {
 public:
  void Reset(uint32_t bytes, uint32_t shift) {
    shift_ = shift;
    bytes_ = bytes;
    const auto pages = bytes >> shift;
    hashes_.assign(pages, 0);
    known_.assign((pages + 63) / 64, 0);
    visited_ = known_;
  }

  void BeginFrame() { std::fill(visited_.begin(), visited_.end(), 0); }

  template<class Hash>
  void Staged(uint32_t first, const uint8_t* data, uint32_t bytes, Hash hash) {
    const auto size = uint32_t(1) << shift_;
    for (; bytes >= size && first < hashes_.size(); ++first, bytes -= size, data += size) {
      hashes_[first] = hash(data, size);
      known_[first >> 6] |= uint64_t(1) << (first & 63);
    }
  }

  template<class CpuMask, class Hash, class Invalidate>
  void Check(uint32_t start, uint32_t length, CpuMask cpu_mask,
             Hash current_hash, Invalidate invalidate) {
    if (!length || start >= bytes_ || length > bytes_ - start) return;
    const uint32_t first = start >> shift_, last = (start + length - 1) >> shift_;
    for (uint32_t word = first >> 6; word <= (last >> 6); ++word) {
      uint64_t mask = known_[word] & ~visited_[word];
      if (word == (first >> 6)) mask &= UINT64_MAX << (first & 63);
      if (word == (last >> 6)) mask &= UINT64_MAX >> (63 - (last & 63));
      if (!mask) continue;
      visited_[word] |= mask;
      mask &= cpu_mask(word);
      while (mask) {
        const uint32_t page = (word << 6) + std::countr_zero(mask);
        mask &= mask - 1;
        ++checked;
        if (current_hash(page << shift_, uint32_t(1) << shift_) != hashes_[page] &&
            invalidate(page)) ++repaired;
      }
    }
  }

  uint64_t checked = 0, repaired = 0;

 private:
  uint32_t shift_ = 0, bytes_ = 0;
  std::vector<uint64_t> hashes_, known_, visited_;
};
}  // namespace wolverine
