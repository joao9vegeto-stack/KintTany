#pragma once
#include <array>
#include <bitset>
#include <cstddef>
#include <cstdint>
#include <utility>

namespace wolverine {
// Track at host page granularity; never trust a fetch address or an
// unchanged descriptor as evidence of unchanged guest contents.
class ReferencePassAccess {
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
    touched_.reset();
    // Requests for the FIRST draw normally precede render-pass entry.
    // Losing them would permit a later upload to overwrite that draw's data.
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
    for(uint32_t p=start/kUnit;p<=(start+length-1)/kUnit;++p)
      if(touched_.test(p)) return false;
    return true;
  }
 private:
  void Mark(uint32_t start,uint32_t length) {
    for(uint32_t p=start/kUnit;p<=(start+length-1)/kUnit;++p) touched_.set(p);
  }
  std::bitset<kBytes/kUnit> touched_{};
  std::array<std::pair<uint32_t,uint32_t>,512> draw_{};
  size_t draw_count_=0;
  bool draw_active_=false,pass_active_=false,draw_unknown_=false;
};
}
