#include "wolverine_geometry.h"
#include <cassert>
#include <vector>

int main() {
  constexpr uint32_t size = 16384;
  std::vector<uint8_t> guest(131 * size);
  auto hash = [](const uint8_t* data, uint32_t bytes) {
    uint64_t h = 0;
    for (uint32_t i = 0; i < bytes; ++i) h = h * 31 + data[i];
    return h;
  };
  wolverine::GeometryPages pages;
  pages.Reset(guest.size(), 14);
  pages.Staged(62, guest.data() + 62 * size, 68 * size, hash);
  // The processor reuses the same address and length on a later frame.
  // Simulate a missed write watch on either side of a 64-page boundary.
  guest[64 * size - 1] = 7;
  guest[64 * size] = 9;
  guest[65 * size] = 8;
  guest[128 * size] = 6;
  guest[129 * size] = 5;
  std::vector<uint32_t> changed;
  auto check = [&](uint32_t address, uint32_t bytes) {
    pages.Check(address, bytes,
      [](uint32_t w) { return w == 1 ? ~uint64_t(2) : UINT64_MAX; }, // GPU owns 65.
      [&](uint32_t a, uint32_t n) { return hash(guest.data() + a, n); },
      [&](uint32_t p) {
        if (p == 129) return false; // Already invalidated by a concurrent watch.
        changed.push_back(p);
        return true;
      });
  };
  check(64 * size - 1, 2);
  check(0, guest.size());
  check(0, guest.size());
  assert((changed == std::vector<uint32_t>{63, 64, 128}));
  assert(pages.checked == 67 && pages.repaired == 3);
  for (auto p : changed) pages.Staged(p, guest.data() + p * size, size, hash);
  pages.BeginFrame();
  changed.clear();
  check(0, 0);
  check(UINT32_MAX - 8, 32);
  check(guest.size() - 1, 2);
  assert(pages.checked == 67);
  check(0, guest.size());
  assert(changed.empty() && pages.checked == 134);
  pages.BeginFrame();
  guest[63 * size + 12288] = 1;
  check(63 * size, size);
  assert((changed == std::vector<uint32_t>{63}));
}
