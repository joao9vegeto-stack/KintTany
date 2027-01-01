// Shaders and matrices in the form the game uses for its full-screen passes.
#include "dx/d3d9_msl.h"
#include "dx/d3d9_shader.h"
#include "host/gpu/metal/ssss_full_cover.h"
#include <cstdio>
#include <vector>
static int checks = 0, failures = 0;
#define CHECK(x) do { ++checks; if (!(x)) { ++failures; printf("full cover line %d: %s\n", __LINE__, #x); } } while (0)
using W = std::vector<uint32_t>;
static std::vector<uint8_t> bytes(const W &w) {
    std::vector<uint8_t> b(w.size() * 4);
    memcpy(b.data(), w.data(), b.size());
    return b;
}
int main() {
    // vs_3_0: dcl_position v0; dcl_position o0; dp4 o0.x..w, v0, c0..c3
    W m = {0xfffe0300, 0x0200001f, 0x80000000, 0x900f0000, 0x0200001f, 0x80000000, 0xe00f0000};
    for (uint32_t k = 0; k < 4; ++k)
        m.insert(m.end(), {0x03000009, 0xe0000000u | (0x10000u << k), 0x90e40000, 0xa0e40000u + k});
    m.push_back(0xffff);
    const auto &p = d9sh::program_for(bytes(m));
    CHECK(p.ok);
    const float w = 1280, h = 720;
    // -0.5..0.5 scaled to the whole target and moved half a pixel up and left.
    const float c[16] = {2, 0, 0, -1 / w, 0, 2, 0, 1 / h, 0, 0, 1, 0, 0, 0, 0, 1};
    const float q[4][2] = {{-.5f, -.5f}, {.5f, -.5f}, {.5f, .5f}, {-.5f, .5f}};
    auto corners = [&](const float *k, uint32_t n, float out[4][4], uint32_t known = 15) {
        for (int i = 0; i < 4; ++i) {
            ssss_cover::Corner in;
            in.input[0] = {{q[i][0], q[i][1], 0, 1}, known};
            if (!ssss_cover::position(p, in, k, n, out[i]))
                return false;
        }
        return true;
    };
    float o[4][4];
    const int32_t vp[4] = {0, 0, 1280, 720};
    CHECK(corners(c, 4, o));
    CHECK(std::fabs(o[0][0] + 1 + 1 / w) < 1e-6f && std::fabs(o[2][1] - 1 - 1 / h) < 1e-6f);
    CHECK(ssss_cover::covers(o, false, 1, vp, 1280, 720, 1));
    CHECK(ssss_cover::covers(o, false, 1, vp, 1280, 720, .67f));
    CHECK(!ssss_cover::covers(o, true, 1, vp, 1280, 720, 1)); // the same order as a strip is a bow tie
    CHECK(ssss_cover::covers(o, false, 2, vp, 1280, 720, 1) != ssss_cover::covers(o, false, 3, vp, 1280, 720, 1));
    CHECK(!ssss_cover::covers(o, false, 1, vp, 1920, 1080, 1)); // part of a larger target
    const int32_t part[4] = {0, 0, 640, 720};
    CHECK(!ssss_cover::covers(o, false, 1, part, 1280, 720, 1));
    std::swap(o[2], o[3]);
    CHECK(ssss_cover::covers(o, true, 1, vp, 1280, 720, 1));
    float small[16];
    memcpy(small, c, sizeof c);
    small[0] = 1.99f;
    CHECK(corners(small, 4, o) && !ssss_cover::covers(o, false, 1, vp, 1280, 720, 1));
    memcpy(small, c, sizeof c);
    small[1] = .3f; // sheared
    CHECK(corners(small, 4, o) && !ssss_cover::covers(o, false, 1, vp, 1280, 720, 1));
    CHECK(!corners(c, 4, o, 7)); // an input this code could not read
    // rsq is not evaluated: a position that depends on it is unknown.
    W bad = {0xfffe0300, 0x0200001f, 0x80000000, 0x900f0000, 0x0200001f, 0x80000000, 0xe00f0000,
             0x02000007, 0x800f0000, 0xa0000000, 0x02000001, 0xe00f0000, 0x80e40000, 0xffff};
    const auto &r = d9sh::program_for(bytes(bad));
    CHECK(r.ok);
    ssss_cover::Corner in;
    float one[4];
    CHECK(!ssss_cover::position(r, in, c, 4, one));
    // A shader for a draw without alpha test or clip planes can discard nothing.
    for (uint32_t version : {0xffff0200u, 0xffff0300u}) {
        const auto &ps = d9sh::program_for(bytes({version, 0x02000001, 0x800f0800, 0xa0e40000, 0xffff}));
        std::string full, plain, why;
        d9msl::PixelVariant v;
        CHECK(ps.ok && d9msl::pixel_source(ps, v, &full, &why));
        v.plain = d9msl::PixelVariant::Plain;
        CHECK(v.key() != 0 && d9msl::pixel_source(ps, v, &plain, &why));
        CHECK(full.find("discard_fragment") != std::string::npos && full.find("fog") != std::string::npos);
        CHECK(plain.find("discard_fragment();") == std::string::npos && plain.size() < full.size());
    }
    printf("full cover: %d checks, %d failures\n", checks, failures);
    return failures != 0;
}
