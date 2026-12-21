#pragma once
#include <algorithm>
#include <cstdint>
#include <unordered_map>
#include <vector>
namespace logan {
// Only vary raster state. A neighbour must have the same shader pair,
// modifications, attachments, topology, depth/stencil and blending. Require
// both orientations to have occurred on at least three other shader pairs.
template<class Items,class Accept>
size_t WarmVariants(Items& items,Accept accept) {
  struct Pair { unsigned mask=0; };
  std::unordered_map<uint64_t,Pair> pairs;
  size_t n=items.size(), families=0, added=0;
  for(size_t i=0;i<n;i++) {
    auto d=items[i].description;
    if (!d.pixel_shader_hash || d.rasterizer_discard || d.stencil_test_enable ||
        d.cull_back==d.cull_front) continue;
    unsigned bit=d.cull_back ? 1 : 2;
    d.cull_back=d.cull_front=0;
    auto& pair=pairs[d.GetHash()];
    pair.mask|=bit;
  }
  for(auto& entry:pairs) if (entry.second.mask==3) ++families;
  if(families<3) return 0;
  // Tail first: recently discovered states in the current cache.
  for(size_t i=n;i>0 && added<32;--i) {
    auto entry=items[i-1];
    auto& d=entry.description;
    if (!d.pixel_shader_hash || d.rasterizer_discard || d.stencil_test_enable ||
        d.cull_back==d.cull_front) continue;
    bool back=d.cull_back;
    d.cull_back=d.cull_front=0;
    auto& pair=pairs[d.GetHash()];
    if(pair.mask==3) continue;
    d.cull_front=back;
    d.cull_back=!back;
    if(!accept(d)) continue;
    pair.mask=3;
    entry.description_hash=d.GetHash();
    items.push_back(entry);
    ++added;
  }
  return added;
}
}
