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
        OutputClock c; const double tick = 1 / 120., lead = tick;
        std::map<uint64_t, double> content, arrived; std::set<uint64_t> live, seen;
        struct Arrival { double at, stamp; uint64_t id; }; std::deque<Arrival> q; uint64_t id = 0, newest = 0;
        double next = 0; std::vector<double> shown; int made = 0, held = 0; uint64_t ln = 0; float lp = -1;
        for (int n = 0; n < 120 * 20; ++n) {
            const double now = n * tick;
            while (next <= now) { const double stamp = next + .0008 * j(r); q.push_back({stamp + .009 + .002 * j(r), stamp, ++id}); content[id] = (id - 1) / fps; next = id / fps; }
            auto gone = [&](uint64_t g) { live.erase(g); };
            while (!q.empty() && q.front().at <= now) { auto a = q.front(); q.pop_front(); live.insert(a.id); newest = a.id; c.add(a.id, a.stamp, gone); }
            auto p = c.pick(now + lead, gone); if (!p.older) continue;
            const bool fresh = seen.insert(p.newer).second; if (now < 3) continue;
            check(live.count(p.older) && live.count(p.newer) && (!p.prior || live.count(p.prior)), "only live pictures", fps);
            held += p.newer != newest; // the reason for all this: nothing waits
            if (fresh) check(p.phase == 0 && p.older == p.newer, "a new picture is first shown as it is", fps);
            check(p.phase == 0 || (p.phase > 1 && p.phase < 1.91f && p.older == p.newer - 1), "made ones lead on from the last two", fps);
            const double t = content[p.newer] + (p.phase > 0 ? (p.phase - 1) / fps : 0);
            if (p.newer == ln && p.phase == lp) continue;
            ln = p.newer; lp = p.phase; made += p.phase > 0; shown.push_back(t);
        }
        double back = 0, sum = 0, sq = 0; for (size_t i = 1; i < shown.size(); ++i) { const double d = shown[i] - shown[i - 1]; back = std::min(back, d); sum += d; sq += d * d; }
        const double mean = sum / (shown.size() - 1), dev = std::sqrt(std::max(0., sq / (shown.size() - 1) - mean * mean)), rate = shown.size() / 17.;
        printf("game %.0f fps: shown %.1f/s, made %.1f/s, step %.2f +- %.2f ms, pictures held back %d\n", fps, rate, made / 17., mean * 1e3, dev * 1e3, held);
        check(held == 0, "no added delay", fps); check(rate > 105, "close to 120 pictures a second", fps); check(back >= -1e-9, "never backwards", fps);
        // At 60 these arrivals straddle a refresh, the worst case: a picture may come one late.
        check(dev < .004, "even steps", fps); check(std::fabs(sum - 17) < .2, "the game's own speed", fps); check(live.size() <= 2, "pictures are given back", fps);
    }
    OutputClock c; auto none = [](uint64_t) {}; c.add(1, 1.0, none); c.pick(1.0, none); c.add(2, 1.3, none);
    c.pick(1.31, none); auto p = c.pick(1.32, none); check(p.newer == 2 && p.phase == 0, "nothing invented across a stall", 0);
    { // Not making: every picture of the game at the first refresh after it is ready.
        OutputClock d; uint64_t last = 0; int seen = 0, late = 0; double next = 0; uint64_t id = 0;
        for (int n = 0; n < 1200; ++n) { const double now = n / 120.; while (next <= now) { d.add(++id, next, none); next += 1 / 47.; }
            auto q = d.latest(none); check(q.phase == 0 && q.older == q.newer, "only the game's pictures", 47); seen += q.older != last; late += q.older != id; last = q.older; }
        check(seen == (int)id && !late && d.size() == 1, "no picture lost or held back", 47);
        check(d.pick(next, none).phase == 0, "starts again from a picture of the game", 47); }
    { // A heavy first moment must not switch the option off for good; a heavy game must.
        MakingBudget b; double now = 0; int on = 0; for (int i = 0; i < 12; ++i) b.cost(30); for (int i = 0; i < 1200; ++i, now += 1 / 120.) { b.cost(i < 60 ? 9 : 2.5); on += b.allowed(now, 6); }
        check(on > 700, "generation comes back", 0);
        MakingBudget c; on = 0; for (int i = 0; i < 2400; ++i, now += 1 / 120.) { const bool go = c.allowed(now, 11); if (go) c.cost(5); on += go; }
        check(on < 400, "generation leaves the game its GPU", 0); }
    printf("SSSS_FRAME_CLOCK_TEST failures=%d\n", failed); return failed != 0;
}
