// frame_output.h - the pictures between the presenter and the display: HDR
// expansion and frame generation (launcher Settings). Objective-C++ only.
#pragma once
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#include <functional>
#include <memory>

namespace gpu {

// Encodes frame-output.metal. One per queue: its textures are reused by every picture.
class FrameEncoder {
  public:
    FrameEncoder(id<MTLDevice> device);
    ~FrameEncoder();
    bool ok() const;
    // Measures the movement between two pictures; kept until the next call.
    void match(id<MTLCommandBuffer> cb, id<MTLTexture> older, id<MTLTexture> newer);
    // Draws the picture at `phase` between them (0: `older` as it is, no match needed).
    // peak > 0: linear light, white at `peak`.
    void draw(id<MTLCommandBuffer> cb, id<MTLTexture> older, id<MTLTexture> newer, float phase,
              float peak, id<MTLTexture> target);

  private:
    struct State;
    std::unique_ptr<State> s_;
};

// What the game's own swapchain uses when Settings ask for HDR or 120.
class FrameOutput {
  public:
    static std::shared_ptr<FrameOutput> create(id<MTLDevice> device, id<MTLCommandQueue> queue,
                                               CAMetalLayer *layer, int w, int h);
    ~FrameOutput();
    void resize(int w, int h);
    id<MTLTexture> acquire();
    void release(id<MTLTexture> t);
    // `cb` finishes drawing `t`; called before it is committed.
    void present(id<MTLCommandBuffer> cb, id<MTLTexture> t, std::function<void(double)> presented);
    struct State;

  private:
    std::shared_ptr<State> s_;
};

} // namespace gpu
