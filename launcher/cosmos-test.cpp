// cosmos-test.cpp - runs cosmos.metal itself on the CPU: every state of the sky must
// give finite, opaque colours, keep the interface readable and go dark at the end.
// With an output directory: renders W H TIME BACK TOUCH LAUNCH UI.rgba OUT.ppm.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <vector>
#pragma clang diagnostic ignored "-Wunknown-attributes"
#pragma clang diagnostic ignored "-Wignored-attributes"
namespace shim {
typedef unsigned uint;
typedef float float2 __attribute__((ext_vector_type(2)));
typedef float float3 __attribute__((ext_vector_type(3)));
typedef float float4 __attribute__((ext_vector_type(4)));
struct F2 { float2 v; F2(float a, float b) : v{a, b} {} };
struct F3 { float3 v; F3(float a, float b, float c) : v{a, b, c} {} };
struct F4 { float4 v; F4(float a, float b, float c, float d) : v{a, b, c, d} {} F4(float3 a, float b) : v{a.x, a.y, a.z, b} {} };
static float dot(float3 a, float3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static float length(float2 a) { return std::sqrt(a.x * a.x + a.y * a.y); }
static float abs(float a) { return std::fabs(a); }
static float max(float a, float b) { return a > b ? a : b; }
static float min(float a, float b) { return a < b ? a : b; }
static float clamp(float a, float l, float h) { return min(max(a, l), h); }
static float3 clamp(float3 a, float3 l, float3 h) { return float3{clamp(a.x, l.x, h.x), clamp(a.y, l.y, h.y), clamp(a.z, l.z, h.z)}; }
static float floor(float a) { return std::floor(a); }
static float2 floor(float2 a) { return float2{std::floor(a.x), std::floor(a.y)}; }
static float fract(float a) { return a - std::floor(a); }
static float3 fract(float3 a) { return float3{fract(a.x), fract(a.y), fract(a.z)}; }
static float mix(float a, float b, float t) { return a + (b - a) * t; }
static float3 mix(float3 a, float3 b, float t) { return a + (b - a) * t; }
static float sqrt(float a) { return std::sqrt(a); }
static float exp(float a) { return std::exp(a); }
static float sin(float a) { return std::sin(a); }
static float smoothstep(float a, float b, float x) { const float t = clamp((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t); }
struct Image { int w = 0, h = 0; std::vector<float4> px; bool soft = false; };
namespace access { enum kind { sample }; }
namespace coord { enum kind { normalized }; }
namespace address { enum kind { clamp_to_edge }; }
namespace filter { enum kind { linear }; }
struct sampler { constexpr sampler(coord::kind, address::kind, filter::kind) {} };
template <class T, access::kind> struct texture2d {
    Image *i;
    float4 sample(sampler, float2 uv) const {
        if (i->px.empty()) return float4{0, 0, 0, 0};
        if (i->soft) {
            const float a = uv.x * i->w - .5f, b = uv.y * i->h - .5f, fx = std::floor(a), fy = std::floor(b);
            const auto at = [&](int c, int d) { return i->px[size_t(std::clamp(d, 0, i->h - 1)) * i->w + std::clamp(c, 0, i->w - 1)]; };
            const int c = int(fx), d = int(fy);
            return (at(c, d) * (1 - a + fx) + at(c + 1, d) * (a - fx)) * (1 - b + fy) + (at(c, d + 1) * (1 - a + fx) + at(c + 1, d + 1) * (a - fx)) * (b - fy);
        }
        const int x = std::clamp(int(uv.x * i->w), 0, i->w - 1), y = std::clamp(int(uv.y * i->h), 0, i->h - 1);
        return i->px[size_t(y) * i->w + x];
    }
};
#define vertex
#define fragment
#define constant const
#define float2(...) F2(__VA_ARGS__).v
#define float3(...) F3(__VA_ARGS__).v
#define float4(...) F4(__VA_ARGS__).v
#include "cosmos-body.inc"
#undef float2
#undef float3
#undef float4
#undef vertex
#undef fragment
#undef constant
} // namespace shim
using namespace shim;
static Image gas(CosmosParams u) { // the first pass, as the launcher draws it
    Image o, none; o.soft = true; o.w = std::max(16, int(u.screen.x) / 6); o.h = std::max(16, int(u.screen.y) / 6); u.sky.w = 1;
    for (int y = 0; y < o.h; ++y) for (int x = 0; x < o.w; ++x) {
        CosmosVertex v; v.uv = float2{(x + .5f) / o.w, (y + .5f) / o.h};
        const float4 c = cosmos_fragment(v, u, {&none}, {&none});
        const auto eight = [](float a) { return std::floor(std::clamp(a, 0.f, 1.f) * 255 + .5f) / 255; };
        o.px.push_back(float4{eight(c.x), eight(c.y), eight(c.z), 1});
    }
    return o;
}
int main(int argc, char **argv) {
    if (argc == 9) {
        const int w = atoi(argv[1]), h = atoi(argv[2]);
        const float launch = float(atof(argv[6])), touch = float(atof(argv[5]));
        Image ui;
        std::ifstream f(argv[7], std::ios::binary);
        if (f) {
            std::vector<uint8_t> raw(size_t(w) * h * 4);
            f.read(reinterpret_cast<char *>(raw.data()), std::streamsize(raw.size()));
            ui.w = w; ui.h = h; ui.px.resize(size_t(w) * h);
            for (size_t i = 0; i < ui.px.size(); ++i) ui.px[i] = float4{raw[i * 4] / 255.f, raw[i * 4 + 1] / 255.f, raw[i * 4 + 2] / 255.f, raw[i * 4 + 3] / 255.f};
        }
        const bool wide = w > h;
        const CosmosParams u{{float(w), float(h), float(atof(argv[3])), float(atof(argv[4]))}, {.5f, .62f, touch, launch}, {1, 0, 1, getenv("KEEP") ? 1.f : 0.f},
                             {wide ? .74f : .5f, wide ? .5f : .4f, wide ? .36f : .19f, 0}};
        Image soft = gas(u);
        std::ofstream o(argv[8], std::ios::binary);
        o << "P6\n" << w << " " << h << "\n255\n";
        for (int y = 0; y < h; ++y) for (int x = 0; x < w; ++x) {
            CosmosVertex v; v.uv = float2{(x + .5f) / w, (y + .5f) / h};
            const float4 c = cosmos_fragment(v, u, {&ui}, {&soft});
            const unsigned char p[3] = {(unsigned char)(c.x * 255 + .5f), (unsigned char)(c.y * 255 + .5f), (unsigned char)(c.z * 255 + .5f)};
            o.write(reinterpret_cast<const char *>(p), 3);
        }
        return 0;
    }
    int failures = 0;
    auto check = [&](bool ok, const char *what, float t) { if (!ok && ++failures < 20) fprintf(stderr, "FAILED %s at %.2f\n", what, t); };
    Image page; page.w = page.h = 1; page.px.assign(1, float4{.5f, .5f, .5f, 1});
    Image none;
    for (int wide = 0; wide < 2; ++wide) for (float t : {0.f, .4f, 9.3f, 100.25f, 3601.f, 40000.5f}) for (float launch : {0.f, .5f, 1.f}) {
        const float w = wide ? 874 : 402, h = wide ? 402 : 874;
        CosmosParams u{{w, h, t, 0}, {.5f, .5f, .3f, launch}, {1, 0, 1, 0}, {.5f, .35f, .2f, 0}};
        float top = 0, sum = 0; int n = 0; Image soft = gas(u);
        for (int y = 0; y < int(h); y += 7) for (int x = 0; x < int(w); x += 5) {
            CosmosVertex v; v.uv = float2{(x + .5f) / w, (y + .5f) / h};
            const float4 c = cosmos_fragment(v, u, {&none}, {&soft});
            check(c.x >= 0 && c.x <= 1 && c.y >= 0 && c.y <= 1 && c.z >= 0 && c.z <= 1 && c.w == 1, "finite colour", t);
            top = std::max(top, c.z); sum += (c.x + c.y + c.z) / 3; ++n;
            if (!launch) { const float4 k = cosmos_fragment(v, u, {&page}, {&soft}); check(std::fabs(k.x - .5f) < .01f, "the interface covers the sky", t); }
        }
        if (!launch) { check(top > .3f, "stars are visible", t); check(sum / n < .22f, "the sky stays dark", t); }
        else if (launch == 1) check(sum / n > .6f, "the launch ends in light", t);
        u.ui.z = 0; CosmosVertex v; v.uv = float2{.5f, .35f};
        check(cosmos_fragment(v, u, {&none}, {&soft}).x == 0, "leaving ends in black", t);
    }
    printf("SSSS_COSMOS_TEST failures=%d\n", failures);
    return failures != 0;
}
