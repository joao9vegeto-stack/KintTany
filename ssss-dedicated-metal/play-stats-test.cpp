#include "play-stats.h"
#include <cmath>
#include <cstdlib>
#include <cstring>
int main() {
    int failed = 0;
    auto check = [&](bool ok, const char *what) { if (!ok) { ++failed; fprintf(stderr, "FAILED %s\n", what); } };
    PlayStats s; double t = 5; std::string line;
    auto play = [&](double seconds, double fps) { const double end = t + seconds; while (t < end) { t += 1 / fps; s.shown(t, t - .03, t - .025, t - .02); auto l = s.line(t, 3); if (!l.empty()) line = l; } };
    play(60, 60); check(std::fabs(s.average() - 60) < .2, "60 frames a second");
    t += 20; play(1, 60); check(s.hitches() == 0 && s.seconds() < 62, "a loading screen is not a hitch");
    t += .8; play(30, 30); check(s.hitches() == 1, "a freeze is one hitch");
    check(line.find("SSSS_DISPLAY fps=30.") == 0 && line.find(" 4:") != line.npos && line.find("to_screen=20.0") != line.npos, "the log line");
    const std::string sum = s.summary(1700000000, 2, 1, 0, 1);
    long long at; double secs, avg, worst, step; int mode, fps, hdr, heat; unsigned steady, hitches; size_t n; int used = 0;
    check(sscanf(sum.c_str(), "SSSS_SESSION 1 %lld %lf %d %d %d %lf %u %u %lf %d %lf %zu%n", &at, &secs, &mode, &fps, &hdr, &avg, &steady, &hitches, &worst, &heat, &step, &n, &used) == 12, "the summary is readable");
    check(n == 18 && steady == 67 && hitches == 1 && std::fabs(worst - 817) < 20, "the summary's numbers");
    play(7200, 50); const std::string longer = s.summary(1, 2, 1, 0, 0); check(longer.size() < 1200, "a long session stays small");
    printf("%s%s\nSSSS_PLAY_STATS_TEST failures=%d\n", sum.c_str(), line.c_str(), failed); return failed != 0;
}
