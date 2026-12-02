#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace wolverine {
// Read each guest word once, compare exact endian-converted bits and install
// only changed chunks. No hashes, approximate equality or shader-layout changes.
template<class CopySwap>
bool InstallConstantWords(uint32_t* dest,uint32_t* source,uint32_t count,CopySwap copy_swap) {
  if (count==1) {
    uint32_t word;
    copy_swap(&word,source,1);
    if (*dest==word) return false;
    *dest=word;
    return true;
  }
  alignas(16) std::array<uint32_t,64> snapshot;
  bool changed=false;
  for(uint32_t offset=0;offset<count;) {
    const uint32_t n=std::min<uint32_t>(64,count-offset);
    copy_swap(snapshot.data(),source+offset,n);
    const size_t bytes=size_t(n)*sizeof(uint32_t);
    if(std::memcmp(dest+offset,snapshot.data(),bytes)!=0) {
      std::memcpy(dest+offset,snapshot.data(),bytes);
      changed=true;
    }
    offset+=n;
  }
  return changed;
}
}
