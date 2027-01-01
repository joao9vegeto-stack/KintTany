// frame-output-clock.h - which picture each refresh of the display shows.
// Plain C++, no Apple types: frame-output-clock-test.cpp drives it.
#pragma once
#include <algorithm>
#include <cstdint>
#include <deque>

// Whether the GPU has room to make pictures. A slow moment pauses it; it is tried
// again after a while, so neither the first picture nor one heavy scene decides for good.
class MakingBudget {
  public:
    // `ms`: what one made picture cost the GPU, the search for movement included.
    void cost(double ms) {
        if (ms <= 0 || ms > 100 || ++seen_ <= 12) return; // pipelines still warming up
        // Another queue's work can fall inside the measured time: trust the low side.
        ms_ = ms_ <= 0 ? ms : ms_ + (ms - ms_) * (ms < ms_ ? 0.15 : 0.03);
    }
    // `game_ms`: the game's own drawing for one of its pictures.
    bool allowed(double now, double game_ms) {
        const double most = std::clamp(15.0 - game_ms, 2.2, 6.0);
        if (now < paused_) return false;
        if (ms_ > most) {
            paused_ = now + wait_;
            wait_ = std::min(20.0, wait_ * 1.6);
            ms_ = 0; seen_ = 0;
            return false;
        }
        if (seen_ > 600) wait_ = 2; // five good seconds
        return true;
    }
    double ms() const { return ms_; }

  private:
    double ms_ = 0, paused_ = -1, wait_ = 2;
    unsigned seen_ = 0;
};

// The game's newest picture goes to the display at the first refresh that can show it,
// never later than without generation: nothing waits for the picture after it. While the
// next one is not there, the refreshes in between show where the movement of the last two
// leads (`phase` past 1). The game itself is never sped up.
class OutputClock {
  public:
    struct Frame { uint64_t id = 0; double stamp = 0; };
    // phase 0: `newer` (== `older`) as the game drew it, and `prior`, the one before it.
    // Above 1: made from both, (phase - 1) of their distance after `newer`.
    struct Pick { uint64_t older = 0, newer = 0; float phase = 0; uint64_t prior = 0; };
    static constexpr double kLongest = 0.045; // farther apart: do not invent anything
    static constexpr double kFarthest = 0.9;  // the real next picture is never overtaken

    // A finished picture, `stamp`: when the game handed it over.
    // Returns through `gone` the ids that will never be shown again.
    template <class F> void add(uint64_t id, double stamp, F &&gone) {
        if (!frames_.empty()) stamp = std::max(stamp, frames_.back().stamp + 1e-4);
        frames_.push_back({id, stamp});
        while (frames_.size() > 2) { gone(frames_.front().id); frames_.pop_front(); }
    }
    template <class F> Pick pick(double shown_at, F &&) {
        Pick p = newest();
        if (!p.newer) return p;
        if (p.newer != current_) { current_ = p.newer; since_ = shown_at; return p; }
        if (!p.prior) return p;
        const double gap = frames_[1].stamp - frames_[0].stamp;
        if (gap >= kLongest) return p;
        const double ahead = std::min((shown_at - since_) / gap, kFarthest);
        if (ahead < 0.08) return p;
        p.older = p.prior;
        p.phase = float(1 + ahead);
        return p;
    }
    // The newest picture, at once: what is shown while nothing is being made.
    template <class F> Pick latest(F &&gone) {
        while (frames_.size() > 1) { gone(frames_.front().id); frames_.pop_front(); }
        Pick p = newest();
        current_ = p.newer;
        return p;
    }
    size_t size() const { return frames_.size(); }

  private:
    Pick newest() const {
        Pick p;
        if (frames_.empty()) return p;
        p.older = p.newer = frames_.back().id;
        if (frames_.size() > 1) p.prior = frames_.front().id;
        return p;
    }
    std::deque<Frame> frames_;
    uint64_t current_ = 0;
    double since_ = 0;
};
