// play-stats.h - what the player really saw: the counters' numbers, one log line
// every ten seconds, and the summary the launcher shows after a match.
// Plain C++; play-stats-test.cpp drives it.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>

class PlayStats {
  public:
    static constexpr double kLoading = 3.0; // a longer gap is a loading screen, not a hitch
    static constexpr double kHitch = 0.12;
    // A game picture reached the display. Times in seconds on one clock.
    void shown(double ts, double sealed, double staged, double submitted) {
        if (last_ >= 0) {
            const double gap = ts - last_;
            if (gap <= 0)
                return;
            const int steps = int(gap * 120 + 0.5);
            ++window_.steps[std::clamp(steps, 0, 12)];
            window_.longest = std::max(window_.longest, gap);
            if (gap < kLoading) {
                seconds_ += gap;
                bucket_seconds_ += gap;
                ++frames_;
                ++bucket_frames_;
                if (gap > kHitch) {
                    ++hitches_;
                    worst_ = std::max(worst_, gap);
                }
            }
            if (bucket_seconds_ >= step_)
                close_bucket();
        } else
            first_ = ts;
        last_ = ts;
        ++window_.frames;
        add(window_.stage, staged - sealed);
        add(window_.submit, submitted - std::max(sealed, staged));
        add(window_.screen, ts - submitted);
    }
    // Every ten seconds: the line for log.txt, or "".
    std::string line(double now, uint64_t drops) {
        if (window_from_ < 0) {
            window_from_ = now;
            drops_ = drops;
        }
        if (now - window_from_ < 10)
            return "";
        const Window w = window_;
        const double s = now - window_from_;
        const double n = w.frames ? w.frames : 1;
        char b[512];
        int at = snprintf(b, sizeof b,
                          "SSSS_DISPLAY fps=%.1f drops=%llu longest_ms=%.0f to_stage=%.1f/%.1f "
                          "to_submit=%.1f/%.1f to_screen=%.1f/%.1f refreshes",
                          w.frames / s, (unsigned long long)(drops - drops_), w.longest * 1e3,
                          w.stage.sum / n * 1e3, w.stage.top * 1e3, w.submit.sum / n * 1e3,
                          w.submit.top * 1e3, w.screen.sum / n * 1e3, w.screen.top * 1e3);
        for (int i = 0; i <= 12 && at < int(sizeof b) - 24; ++i)
            if (w.steps[i])
                at += snprintf(b + at, sizeof b - size_t(at), " %d:%u", i, w.steps[i]);
        window_ = Window{};
        window_from_ = now;
        drops_ = drops;
        return b;
    }
    double seconds() const { return seconds_; }
    double average() const { return seconds_ > 0 ? double(frames_) / seconds_ : 0; }
    unsigned hitches() const { return hitches_; }
    // For the launcher (launcher/theme.inc reads it back with the same order).
    std::string summary(long long started, int mode, int fps, int hdr, int heat) const {
        unsigned steady = 0;
        for (float v : buckets_)
            steady += v >= (fps == 0 ? 28.5f : 57.f);
        char b[256];
        snprintf(b, sizeof b, "SSSS_SESSION 1 %lld %.0f %d %d %d %.1f %u %u %.0f %d\n%.0f %zu",
                 started, seconds_, mode, fps, hdr, average(),
                 buckets_.empty() ? 0 : unsigned(100.0 * steady / buckets_.size() + .5), hitches_,
                 worst_ * 1e3, heat, step_, buckets_.size());
        std::string s = b;
        for (float v : buckets_) {
            snprintf(b, sizeof b, " %.1f", v);
            s += b;
        }
        return s + "\n";
    }

  private:
    struct Part { double sum = 0, top = 0; };
    struct Window {
        unsigned frames = 0, steps[13] = {};
        double longest = 0;
        Part stage, submit, screen;
    };
    static void add(Part &p, double v) {
        v = std::clamp(v, 0.0, 10.0);
        p.sum += v;
        p.top = std::max(p.top, v);
    }
    void close_bucket() {
        buckets_.push_back(float(bucket_frames_ / bucket_seconds_));
        bucket_seconds_ = 0;
        bucket_frames_ = 0;
        if (buckets_.size() < 120)
            return;
        for (size_t i = 0; i < 60; ++i) // half the detail, twice the time
            buckets_[i] = (buckets_[2 * i] + buckets_[2 * i + 1]) / 2;
        buckets_.resize(60);
        step_ *= 2;
    }
    Window window_;
    double window_from_ = -1, first_ = 0, last_ = -1, seconds_ = 0, worst_ = 0, bucket_seconds_ = 0,
           step_ = 5;
    uint64_t frames_ = 0, drops_ = 0;
    unsigned hitches_ = 0, bucket_frames_ = 0;
    std::vector<float> buckets_;
};
