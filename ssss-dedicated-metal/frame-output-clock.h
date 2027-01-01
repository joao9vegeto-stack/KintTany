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
    // `ms`: what one refresh of ours cost the GPU while making pictures.
    void cost(double ms) {
        if (ms <= 0 || ms > 100 || ++seen_ <= 12) return; // pipelines still warming up
        // Another queue's work can fall inside the measured time: trust the low side.
        ms_ = ms_ <= 0 ? ms : ms_ + (ms - ms_) * (ms < ms_ ? 0.15 : 0.03);
    }
    // `game_ms`: the game's own drawing for one of its pictures.
    bool allowed(double now, double game_ms) {
        const double most = std::clamp((15.5 - game_ms) / 2, 2.2, 6.0);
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

// The game's pictures carry the time the game finished them. The display plays
// them `delay` later, so that the next picture is already there when the
// moments between two of them are needed. The game itself is never sped up.
class OutputClock {
  public:
    struct Frame { uint64_t id = 0; double stamp = 0; };
    struct Pick { uint64_t older = 0, newer = 0; float phase = 0; }; // phase 0: `older` as it is
    static constexpr double kLongest = 0.045; // farther apart: do not invent anything

    // A finished picture. `ready` is the first refresh that can show it.
    // Returns through `gone` the ids that will never be shown again.
    template <class F> void add(uint64_t id, double stamp, double ready, double tick, F &&gone) {
        if (!frames_.empty()) {
            const Frame last = frames_.back();
            stamp = std::max(stamp, last.stamp + 1e-4);
            if (stamp - last.stamp < kLongest) {
                // Moments just after the older picture may fall back to it: a third of a
                // refresh less delay for the player and the steps stay even.
                lags_.push_back(std::clamp(ready - last.stamp - tick * 0.3, 0.0, 0.060));
                if (lags_.size() > 24) lags_.pop_front();
                const double want = *std::max_element(lags_.begin(), lags_.end());
                delay_ += delay_ <= 0 ? want : (want - delay_) * (want > delay_ ? 0.25 : 0.04);
            }
        }
        frames_.push_back({id, stamp});
        while (frames_.size() > 5) { gone(frames_.front().id); frames_.pop_front(); }
    }
    template <class F> Pick pick(double shown_at, F &&gone) {
        Pick p;
        if (frames_.empty()) return p;
        now_ = std::max(now_, shown_at - delay_); // never backwards
        while (frames_.size() >= 2 && now_ >= frames_[1].stamp) { gone(frames_.front().id); frames_.pop_front(); }
        p.older = p.newer = frames_[0].id;
        if (frames_.size() < 2 || now_ <= frames_[0].stamp) return p;
        const double gap = frames_[1].stamp - frames_[0].stamp;
        if (gap >= kLongest) return p;
        const double phase = (now_ - frames_[0].stamp) / gap;
        if (phase < 0.08) return p;
        p.newer = frames_[1].id;
        if (phase > 0.92) { p.older = p.newer; return p; }
        p.phase = float(phase);
        return p;
    }
    // The newest picture, at once: what is shown while nothing is being made.
    template <class F> Pick latest(F &&gone) {
        Pick p;
        if (frames_.empty()) return p;
        while (frames_.size() > 1) { gone(frames_.front().id); frames_.pop_front(); }
        now_ = std::max(now_, frames_[0].stamp);
        p.older = p.newer = frames_[0].id;
        return p;
    }
    double delay() const { return delay_; }
    double content_time() const { return now_; }
    size_t size() const { return frames_.size(); }

  private:
    std::deque<Frame> frames_;
    std::deque<double> lags_;
    double delay_ = 0, now_ = -1e18;
};
