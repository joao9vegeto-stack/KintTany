// The whole Direct3D 9 renderer on this Mac's GPU, driven the way the game drives it:
// what gpu_cost.py leaves out must not change a pixel.
#include "host/gpu/d3d9_backend.h"
#include "host/gpu/metal/metal_device.h"
#include "host/present.h"
#include "platform/os.h"
#include "dx/d3d9_shader.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <unistd.h>
void *host_d9_take_stage() { return nullptr; }
bool host_present_drawable(int *, int *) { return false; }
extern "C" double host_game_passes(void);
// The presenter is not part of this test.
bool host_present_stage_into(void *, gpu::Texture, int, int, int, int, gpu::CommandBuffer) { return false; }
bool host_present_stage_texture(gpu::Texture, int, int, int, int, gpu::CommandBuffer) { return false; }
void host_present_track_command(gpu::CommandBuffer) {}
double gpu::MetalDevice::refresh_period(gpu::Swapchain) { return 1.0 / 60; } // no window here
uint32_t host_dump_every(void) { return 0; }
const char *host_dump_dir(void) { return "."; }
int host_write_ppm(const char *, const uint8_t *, int, int) { return 0; }
static int checks = 0, failures = 0;
#define CHECK(x) do { ++checks; if (!(x)) { ++failures; printf("gpu cost line %d: %s (read %06x %06x)\n", __LINE__, #x, seen[0], seen[1]); } } while (0)
using W = std::vector<uint32_t>;
static uint32_t seen[2]; // the last two pixels read, for a failure's message
static D9Backend *gpu_;
static const uint32_t kW = 1280, kH = 720;
static const W kVs = {0xfffe0300, 0x0200001f, 0x80000000, 0x900f0000, 0x0200001f, 0x80000005, 0x900f0001,
                      0x0200001f, 0x80000000, 0xe00f0000, 0x0200001f, 0x80000005, 0xe00f0001,
                      0x02000001, 0xe00f0000, 0x90e40000, 0x02000001, 0xe00f0001, 0x90e40001, 0xffff};
static const W kFlat = {0xffff0300, 0x02000001, 0x800f0800, 0xa0e40000, 0xffff};
static const W kTextured = {0xffff0300, 0x0200001f, 0x80000005, 0x900f0000, 0x0200001f, 0x90000000, 0xa00f0800,
                            0x03000042, 0x800f0000, 0x90e40000, 0xa0e40800, 0x02000001, 0x800f0800, 0x80e40000, 0xffff};
struct State {
    uint32_t rs[256] = {};
    uint32_t texture = 0, clip = 0, color = 1, depth = 2;
    float plane[4] = {};
    State() {
        rs[8] = 3; rs[14] = 1; rs[19] = 2; rs[20] = 2; rs[22] = 1; rs[23] = 4; rs[25] = 8; rs[171] = 1;
        rs[53] = rs[54] = rs[55] = 1; rs[56] = 8; rs[58] = rs[59] = 0xffffffff;
        rs[168] = rs[190] = rs[191] = rs[192] = 15;
    }
};
static void quad(const State &s, float x0, float x1, float z, float r, float g, float b, float a) {
    const float v[4][6] = {{x0, -1, z, 1, 0, 1}, {x1, -1, z, 1, 1, 1}, {x1, 1, z, 1, 1, 0}, {x0, 1, z, 1, 0, 0}};
    static const uint8_t decl[24] = {0, 0, 0, 0, 3, 0, 0, 0, 0, 0, 16, 0, 1, 0, 5, 0, 0xff, 0, 0, 0, 17, 0, 0, 0};
    const float color[4] = {r, g, b, a}, zero[4] = {};
    uint32_t samplers[16 * 14] = {};
    for (int i = 0; i < 16; ++i) {
        samplers[i * 14 + 1] = samplers[i * 14 + 2] = samplers[i * 14 + 3] = 3;
        samplers[i * 14 + 5] = samplers[i * 14 + 6] = 1;
    }
    uint8_t set[256] = {};
    HostD9Draw d{};
    d.target.color[0].id = s.color;
    d.target.depth.id = s.depth;
    d.viewport[2] = kW, d.viewport[3] = kH, d.scissor[2] = kW, d.scissor[3] = kH;
    d.depth_range[1] = 1;
    const W &ps = s.texture ? kTextured : kFlat;
    d.vs = (const uint8_t *)kVs.data(), d.vs_size = uint32_t(kVs.size() * 4);
    d.ps = (const uint8_t *)ps.data(), d.ps_size = uint32_t(ps.size() * 4);
    d.vconst = zero, d.vconst_count = 1, d.pconst = color, d.pconst_count = 1;
    d.decl = decl, d.decl_size = sizeof decl, d.decl_id = 1;
    d.stream[0].stride = 24, d.stream[0].frequency = 1;
    d.inline_vertices = (const uint8_t *)v, d.inline_bytes = sizeof v;
    d.primitive = 6, d.primitive_count = 2;
    d.sampler_texture[0] = s.texture, d.sampler_state = samplers;
    d.render_state = s.rs, d.render_state_set = set;
    d.clip_mask = s.clip;
    memcpy(d.clip_plane[0], s.plane, sizeof s.plane);
    gpu_->draw(d);
}
static void clear(uint32_t flags, uint32_t argb, float z = 1, uint32_t stencil = 0, uint32_t target = 1) {
    HostD9Target t{};
    t.color[0].id = target;
    t.depth.id = 2;
    const int32_t vp[4] = {0, 0, (int32_t)kW, (int32_t)kH};
    gpu_->clear(t, vp, 0, nullptr, flags, argb, z, stencil);
}
// A pixel of the target, as 0xRRGGBB, at a fraction of its width.
static uint32_t at(double x, uint32_t id = 1) {
    static std::vector<uint8_t> px;
    px.assign(size_t(kW) * kH * 4, 0x55);
    if (!gpu_->read(id, 0, 0, px.data(), kW * 4))
        return 0xdeadbeef;
    const uint8_t *q = &px[(size_t(kH / 2) * kW + size_t(x * kW)) * 4];
    seen[0] = seen[1];
    return seen[1] = uint32_t(q[2]) << 16 | uint32_t(q[1]) << 8 | q[0];
}
static void texture(uint32_t id, uint32_t format, uint32_t usage) {
    HostD9TextureDesc t{};
    t.id = id, t.width = kW, t.height = kH, t.levels = 1, t.format = format, t.usage = usage;
    gpu_->define(t);
}
int main() {
    @autoreleasepool {
        setenv("RECOMP_D3D9_SCALE", "1", 1);
        setenv("RECOMP_SSSS_TRY_SIZES", "100", 1);
        id<MTLDevice> mtl = MTLCreateSystemDefaultDevice();
        if (!mtl) {
            puts("gpu cost: no Metal device");
            return 1;
        }
        gpu::MetalDevice device(mtl);
        gpu_ = d9_metal_create(&device);
        CHECK(gpu_ != nullptr);
        if (!gpu_)
            return 1;
        texture(1, 21, HOST_D9_USAGE_RENDERTARGET);
        texture(2, 75, HOST_D9_USAGE_DEPTH);
        texture(3, 21, 0);
        texture(4, 21, HOST_D9_USAGE_RENDERTARGET);
        CHECK(at(.5) == 0); // a new target holds no old memory
        if (getenv("RECOMP_EFFECTS_LATE")) {
            // An object whose combination is new joins the picture a little later, by itself.
            State t;
            t.rs[7] = 1;
            int frames = 0;
            bool missing = false;
            for (; frames < 400; ++frames) {
                clear(3, 0xff00ff00);
                quad(t, -1, 1, .5f, 1, 0, 0, 1);
                const uint32_t c = at(.5);
                CHECK(c == 0xff0000 || c == 0x00ff00);
                if (c == 0xff0000)
                    break;
                missing = true;
                usleep(5000);
            }
            CHECK(missing && frames < 300);
            printf("new combination drawn after %d frames\n", frames);
            // Without the depth test nothing may be left out.
            t.rs[7] = 0, t.rs[27] = 1;
            clear(3, 0xff00ff00);
            quad(t, -1, 1, .5f, 1, 0, 0, 1);
            CHECK(at(.5) == 0xffff00);
            delete gpu_;
            printf("late effects: %d checks, %d failures\n", checks, failures);
            fflush(nullptr);
            _exit(failures != 0);
        }
        std::vector<uint8_t> px(size_t(kW) * kH * 4);
        for (uint32_t i = 0; i < kW * kH; ++i) {
            const bool left = i % kW < kW / 2;
            px[i * 4] = left ? 10 : 200, px[i * 4 + 1] = 50, px[i * 4 + 2] = left ? 200 : 10, px[i * 4 + 3] = 255;
        }
        gpu_->upload(4, 0, 0, px.data(), kW * 4);
        gpu_->upload(3, 0, 0, px.data(), kW * 4);
        CHECK(at(.25, 4) == 0xc8320a && at(.75, 4) == 0x0a32c8);
        State s;
        // A quad over everything replaces everything; one over half keeps the other half.
        clear(3, 0xff00ff00);
        s.texture = 3;
        quad(s, -1, 1, .5f, 0, 0, 0, 1);
        CHECK(at(.25) == 0xc8320a && at(.75) == 0x0a32c8 && at(0) == 0xc8320a && at(.9999) == 0x0a32c8);
        s.texture = 0;
        quad(s, -1, 0, .5f, 1, 0, 0, 1);
        CHECK(at(.25) == 0xff0000 && at(.75) == 0x0a32c8);
        s.rs[27] = 1; // adds: what was there counts
        quad(s, -1, 1, .5f, 0, 1, 0, 1);
        CHECK(at(.25) == 0xffff00 && at(.75) == 0x0affc8);
        s.rs[27] = 0;
        // The depth written before a draw without depth is there after it.
        auto scene = [&] {
            State t;
            clear(3, 0xff000000);
            t.rs[7] = 1;
            quad(t, -1, 0, .2f, 1, 0, 0, 1);
            t.rs[7] = 0;
            t.rs[27] = 1;
            quad(t, -1, 1, .9f, 0, 0, 1, 1);
            t.rs[7] = 1;
            t.rs[27] = 0;
            quad(t, -1, 1, .6f, 0, 1, 0, 1);
        };
        for (int i = 0; i < 3; ++i) {
            scene();
            CHECK(at(.25) == 0xff00ff && at(.75) == 0x00ff00);
        }
        // Alpha test and clip planes still cut when they are on.
        clear(1, 0xff000000);
        s.rs[15] = 1, s.rs[24] = 128, s.rs[25] = 5;
        quad(s, -1, 1, .5f, 1, 1, 1, .2f);
        CHECK(at(.5) == 0);
        quad(s, -1, 1, .5f, 1, 1, 1, .8f);
        CHECK(at(.5) == 0xffffff);
        s.rs[15] = 0;
        quad(s, -1, 1, .5f, 1, 0, 0, .2f);
        CHECK(at(.5) == 0xff0000);
        s.clip = 1, s.plane[0] = 1; // keeps x >= 0
        quad(s, -1, 1, .5f, 0, 0, 1, 1);
        CHECK(at(.25) == 0xff0000 && at(.75) == 0x0000ff);
        s.clip = 0;
        // Nothing uses the stencil until the first draw that does.
        clear(7, 0xff000000);
        s.rs[52] = 1, s.rs[55] = 3, s.rs[57] = 7;
        quad(s, -1, 0, .5f, 1, 0, 0, 1);
        quad(s, 2, 3, .5f, 1, 0, 0, 1);
        CHECK(at(.25) == 0xff0000);
        s.rs[55] = 1, s.rs[56] = 3;
        quad(s, -1, 1, .5f, 0, 0, 1, 1);
        CHECK(at(.25) == 0x0000ff && at(.75) == 0);
        // Every size the phone may choose: one pass a frame, and a target drawn once survives.
        for (int i = 0; i < 560; ++i) {
            @autoreleasepool {
                scene();
                gpu_->present(1, kW, kH);
                if (i % 100 == 60) {
                    CHECK(at(.1, 4) == 0xc8320a && at(.9, 4) == 0x0a32c8);
                    scene();
                    CHECK(at(.25) == 0xff00ff && at(.75) == 0x00ff00);
                }
            }
        }
        const double passes = host_game_passes();
        size_t done = 0, total = 0;
        gpu_->building(&done, &total);
        CHECK(total > 0 && done <= total);
        printf("passes a frame: %.2f\n", passes);
        CHECK(passes > .5 && passes < 1.5);
        delete gpu_; // joins the workers and writes the combinations; the device outlives it
    }
    printf("gpu cost: %d checks, %d failures\n", checks, failures);
    fflush(nullptr);
    _exit(failures != 0);
}
