#pragma once
#include "frame_pacing.h"
#include "gpu/gpu.h"

#include <cstdint>
#include <vector>

// Presenter-thread only. Two small panels, each with its own switch in the
// launcher: the simple counter at the upper left and the technical one at the
// upper right. Both live in the black bars beside a 16:9 picture when the
// screen has them, clear of the touch buttons and of the Dynamic Island.
// Their textures are redrawn four times a second.
class PerformanceOverlay {
  public:
    ~PerformanceOverlay();
    // The technical panel. `mode` 0 draws nothing; `limit` is unused here.
    void draw(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target, int w, int h,
              const FramePacingSnapshot &s, double now, int mode, int limit);
    // The simple counter. `goal`: 30, 60 or 120 pictures a second.
    void draw_simple(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target, int w, int h,
                     const FramePacingSnapshot &s, double now, int goal);
    // What the panels look like, without a GPU (RGBA, premultiplied).
    struct Place { int x = 0, y = 0, w = 0, h = 0; float scale = 1; bool bar = false; };
    static Place place(int w, int h, bool simple);
    static void paint_technical(std::vector<uint8_t> &px, const Place &p, const FramePacingSnapshot &s);
    static void paint_simple(std::vector<uint8_t> &px, const Place &p, const FramePacingSnapshot &s, int goal);

  private:
    struct Panel {
        gpu::Texture texture;
        int w = 0, h = 0;
        double refreshed = -1;
    };
    bool due(gpu::Device *device, const Panel &panel, const Place &p, double now) const;
    void show(gpu::Device *device, gpu::CommandBuffer cb, gpu::Texture target, int w, int h,
              Panel &panel, const Place &p, bool fresh, double now);
    gpu::Device *device_ = nullptr;
    Panel technical_, simple_;
    std::vector<uint8_t> pixels_;
};
