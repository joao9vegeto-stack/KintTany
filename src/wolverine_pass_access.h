#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace wolverine {
// Exact host-page dependency tracking. Word masks avoid a per-page loop,
// while a sparse reset avoids clearing all 16 KiB for a small render pass.
class PassAccess {
 public:
  static constexpr uint32_t kBytes = 1u << 29;
  static constexpr uint32_t kUnit = 4096;
  void BeginDraw(bool enabled) {
    draw_active_=enabled;
    draw_count_=0;
    draw_unknown_=false;
    if (!enabled) pass_active_=false;
  }
  void EndDraw() { draw_active_=false; }
  void BeginPass(bool ordinary) {
    pass_active_=ordinary && draw_active_ && !draw_unknown_;
    if (!pass_active_) return;
    ResetTouched();
    for(size_t i=0;i<draw_count_;++i) Mark(draw_[i].first,draw_[i].second);
  }
  void EndPass() { pass_active_=false; }
  void UnknownWrite() { pass_active_=false; draw_unknown_=true; }
  void Read(uint32_t start,uint32_t length) {
    if (!length || (!draw_active_ && !pass_active_)) return;
    if (start>=kBytes || length>kBytes-start) { UnknownWrite(); return; }
    if (draw_active_) {
      if (draw_count_==draw_.size()) { UnknownWrite(); return; }
      draw_[draw_count_++]={start,length};
    }
    if (pass_active_) Mark(start,length);
  }
  bool CanUpload(uint32_t start,uint32_t length) const {
    if (!pass_active_ || !draw_active_ || draw_unknown_ || !length ||
        start>=kBytes || length>kBytes-start) return false;
    const uint32_t first=start/kUnit,last=(start+length-1)/kUnit;
    for(uint32_t word=first/64;word<=last/64;++word)
      if(touched_[word] & RangeMask(word,first,last)) return false;
    return true;
  }
 private:
  static constexpr size_t kWords=kBytes/kUnit/64;
  static_assert(kWords<=UINT16_MAX);
  static uint64_t RangeMask(uint32_t word,uint32_t first,uint32_t last) {
    const uint64_t low=word==first/64 ? (UINT64_MAX<<(first%64)) : UINT64_MAX;
    const uint64_t high=word==last/64 ? (UINT64_MAX>>(63-last%64)) : UINT64_MAX;
    return low&high;
  }
  void ResetTouched() {
    if(dirty_count_>kWords/8) touched_.fill(0);
    else for(size_t i=0;i<dirty_count_;++i) touched_[dirty_[i]]=0;
    dirty_count_=0;
  }
  void Mark(uint32_t start,uint32_t length) {
    const uint32_t first=start/kUnit,last=(start+length-1)/kUnit;
    for(uint32_t word=first/64;word<=last/64;++word) {
      if(!touched_[word]) dirty_[dirty_count_++]=static_cast<uint16_t>(word);
      touched_[word]|=RangeMask(word,first,last);
    }
  }
  std::array<uint64_t,kWords> touched_{};
  std::array<uint16_t,kWords> dirty_{};
  size_t dirty_count_=0;
  std::array<std::pair<uint32_t,uint32_t>,512> draw_{};
  size_t draw_count_=0;
  bool draw_active_=false,pass_active_=false,draw_unknown_=false;
};
}
