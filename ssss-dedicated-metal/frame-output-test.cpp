// frame-output-test.cpp - runs frame-output.metal itself on the CPU (clang
// vectors stand in for Metal's types) and measures the generated image against
// the true one. With three .ppm files A B C: generates B from A and C; with a fifth
// argument, C from A and B (`phase` past 1, by that much).
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#pragma clang diagnostic ignored "-Wunknown-attributes"
#pragma clang diagnostic ignored "-Wignored-attributes"
namespace shim {
typedef unsigned uint;
typedef float float2 __attribute__((ext_vector_type(2)));
typedef float float3 __attribute__((ext_vector_type(3)));
typedef float float4 __attribute__((ext_vector_type(4)));
typedef int int2 __attribute__((ext_vector_type(2)));
typedef uint uint2 __attribute__((ext_vector_type(2)));
// Metal's constructors: float2(a, b), float2(int2), float4(float3, a), ...
struct F2 { float2 v; F2(float a, float b) : v{a, b} {} F2(uint2 a) : v{(float)a.x, (float)a.y} {}
            F2(int2 a) : v{(float)a.x, (float)a.y} {} operator float2() const { return v; } };
struct F3 { float3 v; F3(float a, float b, float c) : v{a, b, c} {} operator float3() const { return v; } };
struct F4 { float4 v; F4(float a, float b, float c, float d) : v{a, b, c, d} {}
            F4(float2 a, float b, float c) : v{a.x, a.y, b, c} {} F4(float3 a, float b) : v{a.x, a.y, a.z, b} {}
            operator float4() const { return v; } };
struct I2 { int2 v; I2(int a, int b) : v{a, b} {} I2(float2 a) : v{(int)a.x, (int)a.y} {} operator int2() const { return v; } };
struct U2 { uint2 v; U2(uint a, uint b) : v{a, b} {} U2(int2 a) : v{(uint)a.x, (uint)a.y} {} operator uint2() const { return v; } };
static float dot(float3 a, float3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static float length(float2 a) { return std::sqrt(a.x * a.x + a.y * a.y); }
static float abs(float a) { return std::fabs(a); }
static float3 abs(float3 a) { return float3{std::fabs(a.x), std::fabs(a.y), std::fabs(a.z)}; }
static float max(float a, float b) { return a > b ? a : b; }
static float min(float a, float b) { return a < b ? a : b; }
static float clamp(float a, float l, float h) { return min(max(a, l), h); }
static int2 clamp(int2 a, int2 l, int2 h) { return int2{std::clamp(a.x, l.x, h.x), std::clamp(a.y, l.y, h.y)}; }
static float2 floor(float2 a) { return float2{std::floor(a.x), std::floor(a.y)}; }
static float2 abs(float2 a) { return float2{std::fabs(a.x), std::fabs(a.y)}; }
static float4 mix(float4 a, float4 b, float t) { return a + (b - a) * t; }
static float3 mix(float3 a, float3 b, float t) { return a + (b - a) * t; }
static float3 pow(float3 a, float3 b) { return float3{std::pow(a.x, b.x), std::pow(a.y, b.y), std::pow(a.z, b.z)}; }
static float exp(float a) { return std::exp(a); }
static float smoothstep(float a, float b, float x) { const float t = clamp((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t); }
struct Image { int w = 0, h = 0; std::vector<float4> px; Image() = default; Image(int a, int b) : w(a), h(b), px(size_t(a) * b) {} };
namespace access { enum kind { sample, read, write }; }
namespace coord { enum kind { normalized }; }
namespace address { enum kind { clamp_to_edge }; }
namespace filter { enum kind { linear }; }
struct sampler { constexpr sampler(coord::kind, address::kind, filter::kind) {} };
template <class T, access::kind> struct texture2d {
    Image *i;
    uint get_width() const { return i->w; }
    uint get_height() const { return i->h; }
    float4 read(uint2 p) const { return p.x < (uint)i->w && p.y < (uint)i->h ? i->px[size_t(p.y) * i->w + p.x] : float4{0, 0, 0, 0}; }
    void write(float4 v, uint2 p) const { i->px[size_t(p.y) * i->w + p.x] = v; }
    float4 sample(sampler, float2 uv) const {
        const float x = uv.x * i->w - 0.5f, y = uv.y * i->h - 0.5f;
        const float fx = std::floor(x), fy = std::floor(y), ax = x - fx, ay = y - fy;
        auto at = [&](int a, int b) { return i->px[size_t(std::clamp(b, 0, i->h - 1)) * i->w + std::clamp(a, 0, i->w - 1)]; };
        const int a = (int)fx, b = (int)fy;
        return (at(a, b) * (1 - ax) + at(a + 1, b) * ax) * (1 - ay) + (at(a, b + 1) * (1 - ax) + at(a + 1, b + 1) * ax) * ay;
    }
};
#define kernel
#define vertex
#define fragment
#define constant const
#define device
#define float2(...) F2(__VA_ARGS__).v
#define float3(...) F3(__VA_ARGS__).v
#define float4(...) F4(__VA_ARGS__).v
#define int2(...) I2(__VA_ARGS__).v
#define uint2(...) U2(__VA_ARGS__).v
#include "frame-output-body.inc"
#undef float2
#undef float3
#undef float4
#undef int2
#undef uint2
#undef kernel
#undef vertex
#undef fragment
#undef constant
#undef device

struct Pair { Image field[2]; Scene scene; };
static Pair match(Image &a, Image &b) {
    std::vector<Image> la, lb;
    for (int l = 0; l < 4; ++l) {
        Image x(std::max(8, a.w >> (2 + l)), std::max(8, a.h >> (2 + l))), y(x.w, x.h);
        for (uint v = 0; v < (uint)x.h; ++v)
            for (uint u = 0; u < (uint)x.w; ++u) {
                if (!l) { fo_quarter({&a}, {&x}, uint2{u, v}); fo_quarter({&b}, {&y}, uint2{u, v}); }
                else { fo_half({&la.back()}, {&x}, uint2{u, v}); fo_half({&lb.back()}, {&y}, uint2{u, v}); }
            }
        la.push_back(x); lb.push_back(y);
    }
    Pair r;
    for (int side = 0; side < 2; ++side) {
        Image coarse(1, 1);
        for (int l = 3; l >= 0; --l) {
            const int cell = l ? 2 : 4;
            Image f((la[l].w + cell - 1) / cell, (la[l].h + cell - 1) / cell);
            const SearchParams p{float(1 << l), cell, l == 3, l == 0};
            Image &from = side ? lb[l] : la[l], &to = side ? la[l] : lb[l];
            for (uint v = 0; v < (uint)f.h; ++v) for (uint u = 0; u < (uint)f.w; ++u)
                fo_search({&from}, {&to}, {&coarse}, {&f}, p, uint2{u, v});
            if (l == 1 && !side) fo_scene({&f}, r.scene, 0);
            coarse = Image(f.w, f.h);
            for (uint v = 0; v < (uint)f.h; ++v) for (uint u = 0; u < (uint)f.w; ++u) fo_agree({&f}, {&coarse}, uint2{u, v});
        }
        r.field[side] = coarse;
    }
    return r;
}
static Image between(Image &a, Image &b, Pair &m, float phase, float peak = 0) {
    Image o(a.w, a.h); const OutputParams p{phase, 1, peak, 0.02f};
    Image front(m.field[0].w, m.field[0].h), behind = front;
    for (uint v = 0; v < (uint)front.h; ++v) for (uint u = 0; u < (uint)front.w; ++u) if (phase > 1) fo_smooth({&m.field[1]}, {&front}, uint2{u, v}); else fo_carry({&m.field[0]}, {&m.field[1]}, {&front}, {&behind}, p, uint2{u, v});
    for (int y = 0; y < o.h; ++y) for (int x = 0; x < o.w; ++x) {
        OutputVertex v; v.uv = float2{(x + .5f) / o.w, (y + .5f) / o.h};
        o.px[size_t(y) * o.w + x] = fo_fragment(v, {&a}, {&b}, {&front}, {&behind}, p, m.scene);
    }
    return o;
}
static double psnr(const Image &a, const Image &b) {
    double s = 0; for (size_t i = 0; i < a.px.size(); ++i) { const float4 d = a.px[i] - b.px[i]; s += d.x * d.x + d.y * d.y + d.z * d.z; }
    return -10 * std::log10(s / (a.px.size() * 3) + 1e-12);
}
static Image blend(const Image &a, const Image &b) { Image o = a; for (size_t i = 0; i < o.px.size(); ++i) o.px[i] = (a.px[i] + b.px[i]) * .5f; return o; }
static bool load(const char *n, Image &o) {
    FILE *f = fopen(n, "rb"); int w, h, m; if (!f || fscanf(f, "P6 %d %d %d", &w, &h, &m) != 3) return false; fgetc(f);
    std::vector<uint8_t> d(size_t(w) * h * 3); if (fread(d.data(), 1, d.size(), f) != d.size()) return false; fclose(f); o = Image(w, h);
    for (size_t i = 0; i < o.px.size(); ++i) o.px[i] = float4{d[i * 3] / 255.f, d[i * 3 + 1] / 255.f, d[i * 3 + 2] / 255.f, 1}; return true;
}
static void save(const std::string &n, const Image &o) {
    FILE *f = fopen(n.c_str(), "wb"); if (!f) return; fprintf(f, "P6\n%d %d\n255\n", o.w, o.h);
    for (auto &p : o.px) { uint8_t c[3] = {(uint8_t)(clamp(p.x, 0, 1) * 255 + .5f), (uint8_t)(clamp(p.y, 0, 1) * 255 + .5f), (uint8_t)(clamp(p.z, 0, 1) * 255 + .5f)}; fwrite(c, 1, 3, f); } fclose(f);
}
// A textured background that pans, a fighter that crosses it the other way and a fixed bar.
static float noise(float x, float y, int seed) {
    auto h = [&](int a, int b) { uint32_t n = uint32_t(a) * 374761393u + uint32_t(b) * 668265263u + uint32_t(seed) * 69069u; n = (n ^ (n >> 13)) * 1274126177u; return float((n ^ (n >> 16)) & 1023) / 1023.f; };
    const int a = (int)std::floor(x), b = (int)std::floor(y); const float u = x - a, v = y - b;
    return (h(a, b) * (1 - u) + h(a + 1, b) * u) * (1 - v) + (h(a, b + 1) * (1 - u) + h(a + 1, b + 1) * u) * v;
}
static Image scene(float t, int other = 0) {
    Image o(640, 360);
    for (int y = 0; y < o.h; ++y) for (int x = 0; x < o.w; ++x) {
        float r = noise((x + 22 * t) / 23.f, y / 19.f, 1 + other) * .6f, g = noise((x + 22 * t) / 9.f, (y + 3 * t) / 11.f, 2 + other) * .6f, b = .2f + (other ? .5f : 0);
        const float cx = 300 + 30 * t, cy = 200 - 8 * t;
        if (std::fabs(x - cx) < 45 && std::fabs(y - cy) < 80) { r = .5f + .5f * noise((x - cx) / 7.f, (y - cy) / 7.f, 5); g = r * .7f; b = .1f; }
        if (y > 16 && y < 30 && x > 40 && x < 600) { r = (x * x / 37) % 9 < 2; g = .9f; b = .2f; }
        o.px[size_t(y) * o.w + x] = float4{r, g, b, 1};
    }
    return o;
}
} // namespace shim
int main(int argc, char **argv) {
    using namespace shim;
    if (argc >= 4) {
        Image a, b, c; if (!load(argv[1], a) || !load(argv[2], b) || !load(argv[3], c)) return 2;
        if (argc > 5) {
            const float by = atof(argv[5]); Pair m = match(a, b); Image o = between(a, b, m, 1 + by);
            printf("ahead %.2f dB, repeated %.2f dB, disorder %.2f motion %.1f\n", psnr(o, c), psnr(b, c), m.scene.disorder, m.scene.motion * 4);
            save(argv[4], o); return 0;
        }
        Pair m = match(a, c); Image o = between(a, c, m, .5f);
        printf("generated %.2f dB, cross-fade %.2f dB, repeated %.2f dB, residual %.4f still %.4f motion %.1f\n", psnr(o, b), psnr(blend(a, c), b), psnr(a, b), m.scene.residual, m.scene.still, m.scene.motion * 4);
        if (argc > 4) save(argv[4], o);
        return 0;
    }
    int failed = 0;
    auto check = [&](bool ok, const char *what) { if (!ok) { ++failed; fprintf(stderr, "FAILED %s\n", what); } };
    Image a = scene(0), b = scene(.5f), c = scene(1), q = scene(.25f), z = scene(1, 9);
    Pair m = match(a, c); Image o = between(a, c, m, .5f), o4 = between(a, c, m, .25f);
    const double made = psnr(o, b), fade = psnr(blend(a, c), b), third = psnr(o4, q);
    printf("generated %.2f dB, cross-fade %.2f dB, quarter phase %.2f dB, residual %.4f\n", made, fade, third, m.scene.residual);
    check(made > fade + 6, "the generated image beats a cross-fade by 6 dB");
    check(third > fade + 4, "other phases");
    float worst = 0; for (int y = 19; y < 27; ++y) for (int x = 42; x < 598; ++x) worst = std::max(worst, std::fabs(o.px[size_t(y) * o.w + x].x - b.px[size_t(y) * o.w + x].x));
    check(worst < .01f, "the fixed bar stays exact");
    // What the 120 mode shows: half a step past the newest picture.
    Image truth = scene(1.5f), on = between(a, c, m, 1.5f); const double ahead = psnr(on, truth), again = psnr(c, truth);
    printf("ahead %.2f dB, newest repeated %.2f dB\n", ahead, again);
    check(ahead > again + 4, "the picture ahead beats showing the newest twice by 4 dB");
    worst = 0; for (int y = 19; y < 27; ++y) for (int x = 42; x < 598; ++x) worst = std::max(worst, std::fabs(on.px[size_t(y) * on.w + x].x - c.px[size_t(y) * on.w + x].x));
    check(worst < .01f, "the fixed bar stays exact ahead too");
    Pair cut = match(a, z); check(psnr(between(a, z, cut, 1.5f), z) > 60, "after a cut: the new scene as it is"); Image k = between(a, z, cut, .4f), k2 = between(a, z, cut, .6f);
    printf("residual/still: pan %.3f/%.3f, cut %.3f/%.3f\n", m.scene.residual, m.scene.still, cut.scene.residual, cut.scene.still);
    check(psnr(k, a) > 60 && psnr(k2, z) > 60, "a scene cut is never mixed");
    // Smooth pictures, as large as the phone's: blocks of one scene are easily found in the other.
    Image soft[3]; for (int i = 0; i < 3; ++i) { soft[i] = Image(1311, 603); for (int y = 0; y < 603; ++y) for (int x = 0; x < 1311; ++x) {
        const int other = i == 2 ? 9 : 0; const float p = i == 1 ? 30 : 0;
        soft[i].px[size_t(y) * 1311 + x] = float4{noise((x + p) / 41.f, y / 35.f, 1 + other) * .6f, noise((x + p) / 17.f, y / 21.f, 2 + other) * .6f, .2f, 1}; } }
    Pair pan = match(soft[0], soft[1]), jump = match(soft[0], soft[2]);
    printf("disorder: pan %.2f, smooth pan %.2f, cut %.2f, smooth cut %.2f\n", m.scene.disorder, pan.scene.disorder, cut.scene.disorder, jump.scene.disorder);
    check(m.scene.disorder < 2 && pan.scene.disorder < 2 && cut.scene.disorder > 2.5f && jump.scene.disorder > 2.5f, "movement and cuts are told apart");
    check(psnr(between(soft[0], soft[2], jump, .4f), soft[0]) > 60, "a cut between smooth scenes is never mixed");
    Pair still = match(a, a); check(psnr(between(a, a, still, .5f), a) > 60, "a still picture is unchanged");
    const float3 grey = fo_expand(float3{.5f, .5f, .5f}, 3), white = fo_expand(float3{1, 1, 1}, 3), red = fo_expand(float3{1, .2f, .1f}, 3);
    check(std::fabs(grey.x - .2140f) < .001f, "HDR leaves mid tones"); check(std::fabs(white.x - 3) < .001f, "HDR white reaches the peak");
    check(red.x > 2.5f && red.x > 15 * red.y && red.y > 0, "HDR keeps red red"); check(std::fabs(white.x - white.z) < .001f, "HDR keeps white white");
    float last = 0; for (int i = 0; i <= 255; ++i) { const float v = i / 255.f; const float n = fo_expand(float3{v, v, v}, 4).x; check(n >= last, "HDR is monotonic"); last = n; }
    printf("SSSS_FRAME_OUTPUT_TEST failures=%d\n", failed); return failed != 0;
}
