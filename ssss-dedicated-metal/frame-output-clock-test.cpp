#include "frame-output-clock.h"
#include <cmath>
#include <cstdio>
#include <map>
#include <random>
#include <set>
#include <vector>
int main() {
    int failed = 0;
    auto check = [&](bool ok, const char *what, double fps) { if (!ok) { ++failed; fprintf(stderr, "FAILED %s at %.0f\n", what, fps); } };
    for (double fps : {60., 50., 42., 30.}) {
        std::mt19937 r(7); std::uniform_real_distribution<double> j(-1, 1);
        OutputClock c; const double tick = 1 / 120., lead = 2 * tick;
        std::map<uint64_t, double> content; std::set<uint64_t> live;
        struct Arrival { double at, stamp; uint64_t id; }; std::deque<Arrival> q; uint64_t id = 0;
        double next = 0; std::vector<double> shown; int made = 0, same = 0; double worst_delay = 0; uint64_t lo = 0, ln = 0; float lp = -1;
        for (int n = 0; n < 120 * 20; ++n) {
            const double now = n * tick;
            while (next <= now) { const double stamp = next + .0008 * j(r); q.push_back({stamp + .009 + .002 * j(r), stamp, ++id}); content[id] = (id - 1) / fps; next = id / fps; }
            auto gone = [&](uint64_t g) { live.erase(g); };
            while (!q.empty() && q.front().at <= now) { auto a = q.front(); q.pop_front(); live.insert(a.id); c.add(a.id, a.stamp, a.at + lead, tick, gone); }
            auto p = c.pick(now + lead, gone); if (!p.older || now < 3) continue;
            check(live.count(p.older) && live.count(p.newer), "only live pictures", fps);
            const double t = content[p.older] + (content[p.newer] - content[p.older]) * p.phase;
            if (p.older == lo && p.newer == ln && p.phase == lp) { ++same; continue; }
            lo = p.older; ln = p.newer; lp = p.phase; made += p.phase > 0; shown.push_back(t); worst_delay = std::max(worst_delay, now + lead - t);
        }
        double back = 0, sum = 0, sq = 0; for (size_t i = 1; i < shown.size(); ++i) { const double d = shown[i] - shown[i - 1]; back = std::min(back, d); sum += d; sq += d * d; }
        const double mean = sum / (shown.size() - 1), dev = std::sqrt(std::max(0., sq / (shown.size() - 1) - mean * mean)), rate = shown.size() / 17.;
        printf("game %.0f fps: shown %.1f/s, made %.1f/s, step %.2f +- %.2f ms, delay %.1f ms (now %.1f without)\n", fps, rate, made / 17., mean * 1e3, dev * 1e3, worst_delay * 1e3, (.011 + lead) * 1e3);
        check(rate > 105, "close to 120 pictures a second", fps); check(back >= -1e-9, "never backwards", fps);
        check(dev < .003, "even steps", fps); check(std::fabs(sum - 17) < .2, "the game's own speed", fps);
        check(worst_delay < .011 + lead + 1 / fps + .004, "bounded delay", fps); check(live.size() <= 5, "pictures are given back", fps);
    }
    OutputClock c; auto none = [](uint64_t) {}; c.add(1, 1.0, 1.01, .008, none); c.add(2, 1.3, 1.31, .008, none);
    auto p = c.pick(1.2, none); check(p.older == 1 && p.newer == 1 && p.phase == 0, "nothing invented across a stall", 0);
    { // Not making: every picture of the game at the first refresh after it is ready.
        OutputClock d; uint64_t last = 0; int seen = 0, late = 0; double next = 0; uint64_t id = 0;
        for (int n = 0; n < 1200; ++n) { const double now = n / 120.; while (next <= now) { d.add(++id, next, now + .008, 1 / 120., none); next += 1 / 47.; }
            auto q = d.latest(none); check(q.phase == 0 && q.older == q.newer, "only the game's pictures", 47); seen += q.older != last; late += q.older != id; last = q.older; }
        check(seen == (int)id && !late && d.size() == 1, "no picture lost or held back", 47);
        d.pick(next + 1, none); }
    { // A heavy first moment must not switch the option off for good; a heavy game must.
        MakingBudget b; double now = 0; int on = 0; for (int i = 0; i < 12; ++i) b.cost(30); for (int i = 0; i < 1200; ++i, now += 1 / 120.) { b.cost(i < 60 ? 9 : 2.5); on += b.allowed(now, 6); }
        check(on > 700, "generation comes back", 0);
        MakingBudget c; on = 0; for (int i = 0; i < 2400; ++i, now += 1 / 120.) { const bool go = c.allowed(now, 11); if (go) c.cost(5); on += go; }
        check(on < 400, "generation leaves the game its GPU", 0); }
    printf("SSSS_FRAME_CLOCK_TEST failures=%d\n", failed); return failed != 0;
}
