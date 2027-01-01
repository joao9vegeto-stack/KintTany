#include "performance_overlay.h"

#include "ssss_paint.h"

#include <algorithm>
#include <cmath>
#include <cstdio>

using paint::Align;
using paint::Face;
using paint::Paint;
using paint::Rgba;

namespace {
constexpr Rgba kGood{112, 240, 180, 255}, kFair{255, 196, 92, 255}, kPoor{255, 108, 96, 255};
constexpr Rgba kLabel{150, 163, 188, 255}, kValue{240, 244, 252, 255};
Rgba health(double fps, double goal) {
    return fps >= goal * 0.93 ? kGood : fps >= goal * 0.72 ? kFair : kPoor;
}
} // namespace

PerformanceOverlay::~PerformanceOverlay() {
    for (Panel *p : {&technical_, &simple_})
        if (device_ && p->texture)
            device_->destroy(p->texture);
}

PerformanceOverlay::Place PerformanceOverlay::place(int w, int h, bool simple) {
    Place p;
    p.scale = std::clamp(float(h) / 402.f, 1.f, 4.f); // one point of a landscape iPhone
    const float side = (w - h * 16.f / 9.f) / 2;
    p.bar = side >= 64 * p.scale;
    const float pw = p.bar ? std::min(side / p.scale - 10, 78.f) : simple ? 62.f : 96.f;
    const float ph = simple ? 62.f : 108.f;
    p.w = int(pw * p.scale);
    p.h = int(ph * p.scale);
    const float edge = p.bar ? side - 4 * p.scale - p.w : 10 * p.scale; // from the screen's side
    p.x = simple ? int(edge) : int(w - edge - p.w);
    p.y = int((p.bar ? simple ? 32.f : 22.f : 10.f) * p.scale);
    return p;
}

void PerformanceOverlay::paint_technical(std::vector<uint8_t> &px, const Place &p,
                                         const FramePacingSnapshot &s) {
    px.assign(size_t(p.w) * p.h * 4, 0);
    Paint c(px.data(), p.w, p.h, false);
    const float u = p.scale, pad = (p.bar ? 1 : 7) * u;
    if (!p.bar)
        c.box(0, 0, float(p.w), float(p.h), 8 * u, {6, 9, 18, 190});
    static const char *const heat[] = {"normal", "morno", "quente", "crítico"};
    static const Rgba warm[] = {kGood, kValue, kFair, kPoor};
    const int hot = std::clamp(s.heat, 0, 3);
    char v[8][24];
    snprintf(v[0], sizeof v[0], "%.0f fps", s.new_fps);
    snprintf(v[1], sizeof v[1], "%.0f fps", s.display_fps);
    snprintf(v[2], sizeof v[2], "%.1f ms", s.median_ms);
    snprintf(v[3], sizeof v[3], "%.1f ms", s.p95_ms);
    snprintf(v[4], sizeof v[4], "%.1f ms", s.gpu_ms + s.game_gpu_ms);
    snprintf(v[5], sizeof v[5], "%.0f ms", s.age_ms);
    snprintf(v[6], sizeof v[6], "%llu", (unsigned long long)s.drops);
    snprintf(v[7], sizeof v[7], "%s", heat[hot]);
    static const char *const label[] = {"JOGO", "TELA", "QUADRO", "PIOR 5%", "GPU", "ATRASO", "PERDIDOS", "CALOR"};
    const double goal = s.goal > 0 ? std::min(60, s.goal) : 60;
    const Rgba ink[] = {health(s.new_fps, goal), kValue, kValue,
                        s.p95_ms > 2200 / goal ? kPoor : s.p95_ms > 1400 / goal ? kFair : kGood,
                        s.gpu_ms + s.game_gpu_ms > 15 ? kPoor : kValue, kValue, kValue, warm[hot]};
    const float row = (p.h - (p.bar ? 0 : 8 * u)) / 8.f, top = p.bar ? 0 : 4 * u;
    for (int i = 0; i < 8; ++i) {
        const float y = top + row * i;
        const float taken = c.text(pad, y + 2.6f * u, 0, 6.6f * u, label[i], kLabel, Face::Strong);
        c.text(pad + taken + 2 * u, y + .6f * u, p.w - 2 * pad - taken - 2 * u, 9 * u, v[i], ink[i],
               Face::Strong, Align::Right);
    }
}

void PerformanceOverlay::paint_simple(std::vector<uint8_t> &px, const Place &p,
                                      const FramePacingSnapshot &s, int goal) {
    px.assign(size_t(p.w) * p.h * 4, 0);
    Paint c(px.data(), p.w, p.h, false);
    const float u = p.scale, w = float(p.w);
    const double fps = goal > 60 ? s.display_fps : s.new_fps;
    const Rgba ink = health(fps, goal);
    if (!p.bar)
        c.box(0, 0, w, float(p.h), 12 * u, {6, 9, 18, 176});
    char text[16];
    snprintf(text, sizeof text, "%d", int(fps + .5));
    c.text(2 * u, 0, w - 4 * u, 34 * u, text, ink, Face::Heavy, Align::Center);
    c.text(0, 42 * u, w, 9 * u, "FPS", kLabel, Face::Strong, Align::Center, .14f);
    // How much of the chosen rate that is, for a glance without reading.
    const float bar = std::min(w - 12 * u, 44 * u), x = (w - bar) / 2, y = 56.5f * u, t = 2.6f * u;
    c.box(x, y, bar, t, t / 2, {70, 80, 104, 190});
    c.box(x, y, std::max(t, bar * float(std::clamp(fps / goal, 0.0, 1.0))), t, t / 2, ink);
}

bool PerformanceOverlay::due(gpu::Device *device, const Panel &panel, const Place &p, double now) const {
    return !panel.texture || device != device_ || panel.w != p.w || panel.h != p.h ||
           now - panel.refreshed >= .25;
}

void PerformanceOverlay::show(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target,
                              int w, int h, Panel &panel, const Place &p, bool fresh, double now) {
    if (fresh) {
        if (device_ != device) { // the textures of another device went with it
            technical_ = simple_ = Panel{};
            device_ = device;
        }
        if (panel.texture && (panel.w != p.w || panel.h != p.h)) {
            device->destroy(panel.texture);
            panel.texture = {};
        }
        if (!panel.texture)
            panel.texture = device->create_texture(
                {p.w, p.h, gpu::Format::RGBA8, gpu::UsageSampled | gpu::UsageCpu, 1});
        panel.w = p.w;
        panel.h = p.h;
        panel.refreshed = now;
        if (panel.texture)
            device->upload(panel.texture, {0, 0, p.w, p.h}, pixels_.data(), p.w * 4);
    }
    if (!panel.texture)
        return;
    gpu::RenderState state;
    state.color_format[0] = device->describe(target).format;
    state.color_count = 1;
    state.blend_enabled = true;
    state.src_rgb = state.src_alpha = gpu::Blend::One;
    state.dst_rgb = state.dst_alpha = gpu::Blend::OneMinusSrcAlpha;
    gpu::Pipeline pipeline = device->render_pipeline("hud", state);
    if (!pipeline)
        return;
    const float rect[] = {2.f * p.x / w - 1, 1 - 2.f * p.y / h, 2.f * p.w / w, -2.f * p.h / h};
    gpu::RenderPass pass;
    pass.color_count = 1;
    pass.color[0].texture = target;
    pass.color[0].load = gpu::Load::Load;
    pass.color[0].store = gpu::Store::Store;
    device->begin_render_pass(cb, pass);
    device->set_pipeline(cb, pipeline);
    device->set_bytes(cb, gpu::Stage::Vertex, 0, rect, sizeof rect);
    device->set_texture(cb, gpu::Stage::Fragment, 0, panel.texture);
    gpu::SamplerState linear;
    linear.mag = linear.min = gpu::Filter::Linear;
    device->set_sampler(cb, gpu::Stage::Fragment, 0, linear);
    device->draw(cb, gpu::Primitive::TriangleStrip, 0, 4);
    device->end_render_pass(cb);
}

void PerformanceOverlay::draw(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target,
                              int w, int h, const FramePacingSnapshot &s, double now, int mode, int) {
    if (!mode || !device || !target || !cb || w <= 0 || h <= 0)
        return;
    const Place p = place(w, h, false);
    const bool fresh = due(device, technical_, p, now);
    if (fresh)
        paint_technical(pixels_, p, s);
    show(device, cb, target, w, h, technical_, p, fresh, now);
}

void PerformanceOverlay::draw_simple(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target,
                                     int w, int h, const FramePacingSnapshot &s, double now, int goal) {
    if (!device || !target || !cb || w <= 0 || h <= 0)
        return;
    const Place p = place(w, h, true);
    const bool fresh = due(device, simple_, p, now);
    if (fresh)
        paint_simple(pixels_, p, s, goal);
    show(device, cb, target, w, h, simple_, p, fresh, now);
}
