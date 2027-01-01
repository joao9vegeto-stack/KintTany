// frame_output.mm - see frame_output.h.
#include "frame_output.h"

#include "frame-output-clock.h"
#include "frame_output_msl.h"

#import <Foundation/Foundation.h>
#import <QuartzCore/QuartzCore.h>
#import <TargetConditionals.h>
#if TARGET_OS_IPHONE
#import <QuartzCore/CAMetalDisplayLink.h>
#import <UIKit/UIKit.h>
#endif

#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <thread>
#include <vector>

// Pictures a second really given to the display; 0 while this output is not in use.
static std::atomic<double> g_shown_fps{0};
static std::atomic<int> g_generating{0};
extern "C" double host_output_fps(void) { return g_shown_fps.load(); }
extern "C" int host_output_generating(void) { return g_generating.load(); }
extern "C" int host_heat(void) { return (int)NSProcessInfo.processInfo.thermalState; }
extern "C" double host_game_gpu_ms(void); // d3d9_metal.mm

namespace gpu {
namespace {
constexpr int kLevels = 4;
// Layouts of the structs in frame-output.metal.
struct SearchParams { float scale; int cell, coarsest, finest; };
struct OutputParams { float phase; int generate; float peak, cut; };
} // namespace

struct FrameEncoder::State {
    id<MTLDevice> device;
    id<MTLLibrary> library;
    id<MTLComputePipelineState> quarter, half, search, agree, carry, smooth, scene;
    id<MTLRenderPipelineState> draw8, draw16;
    id<MTLTexture> luma[2][kLevels], raw[2][kLevels], field[2][kLevels], front, behind;
    id<MTLBuffer> stats;
    NSUInteger w = 0, h = 0;

    id<MTLComputePipelineState> compute(NSString *name) {
        NSError *error = nil;
        id<MTLFunction> f = [library newFunctionWithName:name];
        id<MTLComputePipelineState> p =
            f ? [device newComputePipelineStateWithFunction:f error:&error] : nil;
        if (!p)
            fprintf(stderr, "SSSS_FRAME_OUTPUT_ERROR %s: %s\n", name.UTF8String,
                    error ? error.localizedDescription.UTF8String : "missing");
        return p;
    }
    id<MTLRenderPipelineState> render(MTLPixelFormat format) {
        NSError *error = nil;
        MTLRenderPipelineDescriptor *d = [MTLRenderPipelineDescriptor new];
        d.vertexFunction = [library newFunctionWithName:@"fo_vertex"];
        d.fragmentFunction = [library newFunctionWithName:@"fo_fragment"];
        d.colorAttachments[0].pixelFormat = format;
        id<MTLRenderPipelineState> p = [device newRenderPipelineStateWithDescriptor:d error:&error];
        if (!p)
            fprintf(stderr, "SSSS_FRAME_OUTPUT_ERROR pipeline: %s\n",
                    error ? error.localizedDescription.UTF8String : "unknown");
        return p;
    }
    id<MTLTexture> texture(MTLPixelFormat format, NSUInteger tw, NSUInteger th) {
        MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
                                                                                      width:tw
                                                                                     height:th
                                                                                  mipmapped:NO];
        d.storageMode = MTLStorageModePrivate;
        d.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
        return [device newTextureWithDescriptor:d];
    }
    void size(NSUInteger nw, NSUInteger nh) {
        if (w == nw && h == nh)
            return;
        w = nw;
        h = nh;
        for (int l = 0; l < kLevels; ++l) {
            const NSUInteger lw = std::max<NSUInteger>(8, w >> (2 + l)),
                             lh = std::max<NSUInteger>(8, h >> (2 + l));
            const NSUInteger cell = l ? 2 : 4;
            const NSUInteger fw = (lw + cell - 1) / cell, fh = (lh + cell - 1) / cell;
            for (int side = 0; side < 2; ++side) {
                luma[side][l] = texture(MTLPixelFormatR16Float, lw, lh);
                raw[side][l] = texture(MTLPixelFormatRGBA16Float, fw, fh);
                field[side][l] = texture(MTLPixelFormatRGBA16Float, fw, fh);
            }
            if (!l) {
                front = texture(MTLPixelFormatRGBA16Float, fw, fh);
                behind = texture(MTLPixelFormatRGBA16Float, fw, fh);
            }
        }
    }
    static void run(id<MTLComputeCommandEncoder> e, id<MTLTexture> over) {
        [e dispatchThreads:MTLSizeMake(over.width, over.height, 1)
            threadsPerThreadgroup:MTLSizeMake(8, 8, 1)];
    }
};

FrameEncoder::FrameEncoder(id<MTLDevice> device) : s_(std::make_unique<State>()) {
    s_->device = device;
    NSError *error = nil;
    s_->library = [device newLibraryWithSource:[NSString stringWithUTF8String:kFrameOutputMsl]
                                       options:nil
                                         error:&error];
    if (!s_->library) {
        fprintf(stderr, "SSSS_FRAME_OUTPUT_ERROR library: %s\n",
                error ? error.localizedDescription.UTF8String : "unknown");
        return;
    }
    s_->quarter = s_->compute(@"fo_quarter");
    s_->half = s_->compute(@"fo_half");
    s_->search = s_->compute(@"fo_search");
    s_->agree = s_->compute(@"fo_agree");
    s_->carry = s_->compute(@"fo_carry");
    s_->smooth = s_->compute(@"fo_smooth");
    s_->scene = s_->compute(@"fo_scene");
    s_->draw8 = s_->render(MTLPixelFormatBGRA8Unorm);
    s_->draw16 = s_->render(MTLPixelFormatRGBA16Float);
    s_->stats = [device newBufferWithLength:16 options:MTLResourceStorageModeShared];
}
FrameEncoder::~FrameEncoder() = default;
bool FrameEncoder::ok() const {
    return s_->quarter && s_->half && s_->search && s_->agree && s_->carry && s_->smooth && s_->scene &&
           s_->draw8 && s_->draw16 && s_->stats;
}

void FrameEncoder::match(id<MTLCommandBuffer> cb, id<MTLTexture> older, id<MTLTexture> newer) {
    State &s = *s_;
    s.size(newer.width, newer.height);
    // Serial encoder: every dispatch sees what the one before it wrote.
    id<MTLComputeCommandEncoder> e = [cb computeCommandEncoder];
    for (int side = 0; side < 2; ++side)
        for (int l = 0; l < kLevels; ++l) {
            [e setComputePipelineState:l ? s.half : s.quarter];
            [e setTexture:l ? s.luma[side][l - 1] : (side ? newer : older) atIndex:0];
            [e setTexture:s.luma[side][l] atIndex:1];
            State::run(e, s.luma[side][l]);
        }
    for (int side = 0; side < 2; ++side)
        for (int l = kLevels - 1; l >= 0; --l) {
            const SearchParams p{float(1 << l), l ? 2 : 4, l == kLevels - 1, l == 0};
            [e setComputePipelineState:s.search];
            [e setTexture:s.luma[side][l] atIndex:0];
            [e setTexture:s.luma[1 - side][l] atIndex:1];
            [e setTexture:s.field[side][std::min(l + 1, kLevels - 1)] atIndex:2];
            [e setTexture:s.raw[side][l] atIndex:3];
            [e setBytes:&p length:sizeof p atIndex:0];
            State::run(e, s.raw[side][l]);
            [e setComputePipelineState:s.agree];
            [e setTexture:s.raw[side][l] atIndex:0];
            [e setTexture:s.field[side][l] atIndex:1];
            State::run(e, s.field[side][l]);
        }
    [e setComputePipelineState:s.scene];
    [e setTexture:s.raw[0][1] atIndex:0];
    [e setBuffer:s.stats offset:0 atIndex:0];
    [e dispatchThreads:MTLSizeMake(1, 1, 1) threadsPerThreadgroup:MTLSizeMake(1, 1, 1)];
    [e endEncoding];
}

void FrameEncoder::draw(id<MTLCommandBuffer> cb, id<MTLTexture> older, id<MTLTexture> newer,
                        float phase, float peak, id<MTLTexture> target) {
    State &s = *s_;
    const bool make = phase > 0 && older != newer && s.front;
    const OutputParams p{phase, make, peak, 0.02f};
    if (make) {
        id<MTLComputeCommandEncoder> e = [cb computeCommandEncoder];
        [e setComputePipelineState:phase > 1 ? s.smooth : s.carry];
        [e setTexture:s.field[0][0] atIndex:0];
        [e setTexture:s.field[1][0] atIndex:1];
        [e setTexture:s.front atIndex:2];
        [e setTexture:s.behind atIndex:3];
        [e setBytes:&p length:sizeof p atIndex:0];
        State::run(e, s.front);
        [e endEncoding];
    }
    MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
    pass.colorAttachments[0].texture = target;
    pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
    pass.colorAttachments[0].storeAction = MTLStoreActionStore;
    id<MTLRenderCommandEncoder> e = [cb renderCommandEncoderWithDescriptor:pass];
    [e setRenderPipelineState:target.pixelFormat == MTLPixelFormatRGBA16Float ? s.draw16 : s.draw8];
    id<MTLTexture> plain = make ? newer : older; // the shader shows `next` when it makes nothing
    [e setFragmentTexture:older atIndex:0];
    [e setFragmentTexture:plain atIndex:1];
    [e setFragmentTexture:make ? s.front : plain atIndex:2];
    [e setFragmentTexture:make ? s.behind : plain atIndex:3];
    [e setFragmentBytes:&p length:sizeof p atIndex:0];
    [e setFragmentBuffer:s.stats offset:0 atIndex:1];
    [e drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
    [e endEncoding];
}
} // namespace gpu

#if TARGET_OS_IPHONE
API_AVAILABLE(ios(17.0))
@interface SsssOutputLink : NSObject <CAMetalDisplayLinkDelegate>
@property(nonatomic) std::function<void(CAMetalDisplayLinkUpdate *)> *step;
@end
@implementation SsssOutputLink
- (void)metalDisplayLink:(CAMetalDisplayLink *)link needsUpdate:(CAMetalDisplayLinkUpdate *)update {
    if (self.step)
        (*self.step)(update);
}
@end

namespace gpu {
struct FrameOutput::State : std::enable_shared_from_this<FrameOutput::State> {
    struct Slot {
        id<MTLTexture> texture;
        uint64_t id = 0; // the picture it holds, in the clock's terms
        int users = 0;   // the writer, the clock and unfinished GPU work
    };
    id<MTLDevice> device;
    id<MTLCommandQueue> queue, own; // the game's and the display's
    CAMetalLayer *layer;
    std::unique_ptr<FrameEncoder> encoder;
    bool hdr = false;
    std::mutex mutex; // everything down to `clock`
    int w = 0, h = 0;
    std::vector<Slot> slots;
    uint64_t next_id = 1;
    OutputClock clock;
    double stamps[8] = {}; // when the game handed over each of its last pictures
    double waited = 0;     // from there to the display, of those shown this second
    unsigned arrived = 0;
    std::atomic<bool> generate{false}, active{true}, stop{false}, hot{false};
    std::atomic<double> last_step{0}, lead{1 / 60.0}, match_ms{0};
    std::atomic<float> headroom{1};
    std::atomic<int> working{0};
    std::thread thread;
    CFRunLoopRef loop = nullptr;
    std::vector<id> observers;
    // The display thread's own.
    uint64_t matched_old = 0, matched_new = 0;
    OutputClock::Pick last;
    float peak = 1;
    double window = 0, polled = 0;
    unsigned steps = 0, shown = 0, made = 0, skipped = 0;
    std::atomic<unsigned> real{0}, total{0}; // the game's pictures: this second, ever
    std::mutex budget_mutex;
    MakingBudget budget;
    double brightness_since = 0, hdr_told = 0;

    void unuse(id<MTLTexture> t) { // mutex held
        for (auto &s : slots)
            if (s.texture == t && s.users > 0)
                --s.users;
    }
    void unuse(uint64_t id) { // mutex held
        for (auto &s : slots)
            if (s.id == id && s.users > 0) {
                --s.users;
                return;
            }
    }
    id<MTLTexture> find(uint64_t id) { // mutex held
        for (auto &s : slots)
            if (s.id == id)
                return s.texture;
        return nil;
    }
    id<MTLTexture> acquire() {
        std::lock_guard lock(mutex);
        for (auto it = slots.begin(); it != slots.end();)
            if (!it->users && ((int)it->texture.width != w || (int)it->texture.height != h))
                it = slots.erase(it);
            else
                ++it;
        for (auto &s : slots)
            if (!s.users) {
                s.users = 1;
                s.id = 0;
                return s.texture;
            }
        if (slots.size() >= 12)
            return nil;
        MTLTextureDescriptor *d =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                               width:w
                                                              height:h
                                                           mipmapped:NO];
        d.storageMode = MTLStorageModePrivate;
        d.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget;
        id<MTLTexture> t = [device newTextureWithDescriptor:d];
        if (t)
            slots.push_back({t, 0, 1});
        return t;
    }
    // HDR without generation, and the way out when the display link does not answer.
    void direct(id<MTLCommandBuffer> cb, id<MTLTexture> t, std::function<void(double)> presented) {
        id<CAMetalDrawable> drawable = [layer nextDrawable];
        if (drawable) {
            encoder->draw(cb, t, t, 0, hdr ? level() : 0, drawable.texture);
            if (presented) {
                auto fn = std::make_shared<std::function<void(double)>>(std::move(presented));
                [drawable addPresentedHandler:^(id<MTLDrawable> d) {
                  (*fn)(d.presentedTime);
                }];
            }
            [cb presentDrawable:drawable];
        }
        auto self = shared_from_this();
        [cb addCompletedHandler:^(id<MTLCommandBuffer>) {
          std::lock_guard lock(self->mutex);
          self->unuse(t);
        }];
    }
    void present(id<MTLCommandBuffer> cb, id<MTLTexture> t, std::function<void(double)> presented) {
        const double now = CACurrentMediaTime();
        if (generate && active && total > 30 && now - last_step > 1.5) {
            fprintf(stderr, "SSSS_FRAMEGEN_STOPPED the display link does not answer; showing the "
                            "game's pictures directly\n");
            finish(false);
        }
        if (!generate) {
            direct(cb, t, std::move(presented));
            return;
        }
        uint64_t number;
        {
            std::lock_guard lock(mutex);
            number = next_id++;
            for (auto &s : slots)
                if (s.texture == t)
                    s.id = number;
        }
        ++real;
        ++total;
        auto self = shared_from_this();
        auto fn = std::make_shared<std::function<void(double)>>(std::move(presented));
        [cb addCompletedHandler:^(id<MTLCommandBuffer>) {
          const double done = CACurrentMediaTime();
          {
              std::lock_guard lock(self->mutex);
              self->stamps[number % 8] = now;
              self->clock.add(number, now, [&](uint64_t old) { self->unuse(old); });
          }
          // The presenter may go on: the picture is ours now.
          if (*fn)
              (*fn)(done);
        }];
    }
    float level() {
        const double now = CACurrentMediaTime();
        if (now - polled > 0.25) {
            polled = now;
            std::weak_ptr<State> weak = shared_from_this();
            dispatch_async(dispatch_get_main_queue(), ^{
              if (auto s = weak.lock())
                  s->headroom = (float)UIScreen.mainScreen.currentEDRHeadroom;
            });
        }
        // The display only makes room once something brighter than white is on it, so
        // start there instead of waiting for the room: the other way round nothing
        // ever happens. Without an answer after a few seconds (Low Power Mode, or the
        // screen already at full brightness) highlights would only clip: hold back.
        const float room = headroom.load();
        if (!brightness_since)
            brightness_since = now;
        if (room > 1.1f)
            brightness_since = now;
        const double silent = now - brightness_since;
        if (silent > 90)
            brightness_since = now - 1; // ask again, seldom: a screen asked to glow is a warm one
        const float want = room > 1.1f ? std::clamp(room, 1.5f, 4.0f) : silent < 5 ? 2.5f : 1.0f;
        peak += (want - peak) * 0.04f;
        if (now - hdr_told > 10) {
            hdr_told = now;
            fprintf(stderr, "SSSS_HDR peak=%.2f headroom=%.2f\n", peak, room);
        }
        return peak;
    }
    void step(CAMetalDisplayLinkUpdate *update) API_AVAILABLE(ios(17.0)) {
        const double now = CACurrentMediaTime();
        last_step = now;
        if (!active || stop)
            return;
        const double at = update.targetPresentationTimestamp;
        if (at > now && at - now < 0.1)
            lead = lead + (at - now - lead) * 0.05;
        if (!window)
            window = now;
        ++steps;
        if (now - window >= 1.0) {
            g_shown_fps = shown / (now - window);
            const unsigned game = real.exchange(0);
            if (++reports % 10 == 1)
                fprintf(stderr,
                        "SSSS_FRAMEGEN game=%u shown=%u made=%u refreshes=%u late=%u to_screen=%.1f "
                        "lead=%.1f gpu_ms=%.2f peak=%.2f hot=%d\n",
                        game, shown, made, steps, skipped, to_screen_ms(), lead * 1e3,
                        making_ms(), hdr ? peak : 0.f, (int)hot);
            window = now;
            steps = shown = made = skipped = 0;
            hot = NSProcessInfo.processInfo.thermalState >= NSProcessInfoThermalStateSerious;
        }
        if (working >= 3) { // the GPU is behind; adding to it helps nobody
            ++skipped;
            return;
        }
        OutputClock::Pick p;
        bool allowed = false;
        id<MTLTexture> older, newer, prior;
        {
            std::lock_guard lock(mutex);
            // A hot phone, or a GPU without room: the game's own pictures, at once.
            bool make = !hot;
            if (make) {
                std::lock_guard held(budget_mutex);
                make = budget.allowed(now, host_game_gpu_ms());
            }
            allowed = make;
            const auto gone = [&](uint64_t old) { unuse(old); };
            p = make ? clock.pick(at, gone) : clock.latest(gone);
            if (!p.older || (p.older == last.older && p.newer == last.newer && p.phase == last.phase))
                return;
            older = find(p.older);
            newer = find(p.newer);
            if (!older || !newer)
                return;
            if (p.phase > 0 && working >= 2) { // the game's own pictures come first
                ++skipped;
                return;
            }
            // The movement that leads to this picture, for the refreshes after it.
            if (allowed && p.phase == 0 && p.prior && matched_new != p.newer)
                prior = find(p.prior);
            for (auto &s : slots) {
                if (s.texture == older)
                    ++s.users;
                if (s.texture == newer)
                    ++s.users;
                if (prior && (s.texture == prior || s.texture == newer))
                    ++s.users;
            }
        }
        last = p;
        const bool making = p.phase > 0;
        id<MTLCommandBuffer> cb = [own commandBuffer];
        if (making && (matched_old != p.older || matched_new != p.newer)) {
            encoder->match(cb, older, newer);
            matched_old = p.older;
            matched_new = p.newer;
        }
        encoder->draw(cb, older, newer, p.phase, hdr ? level() : 0, update.drawable.texture);
        auto self = shared_from_this();
        if (!making) {
            const uint64_t picture = p.newer;
            [update.drawable addPresentedHandler:^(id<MTLDrawable> d) {
              std::lock_guard lock(self->mutex);
              const double took = d.presentedTime - self->stamps[picture % 8];
              if (d.presentedTime > 0 && took > 0 && took < 0.5) {
                  self->waited += took;
                  ++self->arrived;
              }
            }];
        }
        [cb presentDrawable:update.drawable];
        ++working;
        [cb addCompletedHandler:^(id<MTLCommandBuffer> done) {
          const double ms = (done.GPUEndTime - done.GPUStartTime) * 1e3;
          if (done.status == MTLCommandBufferStatusError) {
              static std::atomic<int> told{0};
              if (told++ < 3)
                  fprintf(stderr, "SSSS_FRAMEGEN_GPU_ERROR %s\n",
                          done.error.localizedDescription.UTF8String);
          }
          if (making) {
              std::lock_guard held(self->budget_mutex);
              self->budget.cost(ms + self->match_ms);
          }
          --self->working;
          std::lock_guard lock(self->mutex);
          self->unuse(older);
          self->unuse(newer);
        }];
        [cb commit];
        if (prior) { // after the picture itself, which waits for nothing
            id<MTLCommandBuffer> ahead = [own commandBuffer];
            encoder->match(ahead, prior, newer);
            matched_old = p.prior;
            matched_new = p.newer;
            [ahead addCompletedHandler:^(id<MTLCommandBuffer> done) {
              self->match_ms = (done.GPUEndTime - done.GPUStartTime) * 1e3;
              std::lock_guard lock(self->mutex);
              self->unuse(prior);
              self->unuse(newer);
            }];
            [ahead commit];
        }
        ++shown;
        made += making;
    }
    unsigned reports = 0;
    double making_ms() {
        std::lock_guard held(budget_mutex);
        return budget.ms();
    }
    double to_screen_ms() {
        std::lock_guard lock(mutex);
        const double ms = arrived ? waited / arrived * 1e3 : 0;
        waited = arrived = 0;
        return ms;
    }
    void start() API_AVAILABLE(ios(17.0)) {
        last_step = CACurrentMediaTime();
        generate = true;
        g_generating = 1;
        State *s = this; // joined in finish(), before this goes
        thread = std::thread([s] {
            pthread_setname_np("ssss-display");
            pthread_set_qos_class_self_np(QOS_CLASS_USER_INTERACTIVE, 0);
            @autoreleasepool {
                std::function<void(CAMetalDisplayLinkUpdate *)> step =
                    [s](CAMetalDisplayLinkUpdate *u) {
                        @autoreleasepool {
                            s->step(u);
                        }
                    };
                SsssOutputLink *target = [SsssOutputLink new];
                target.step = &step;
                CAMetalDisplayLink *link = [[CAMetalDisplayLink alloc] initWithMetalLayer:s->layer];
                link.delegate = target;
                link.preferredFrameRateRange = CAFrameRateRangeMake(80, 120, 120);
                link.preferredFrameLatency = 1; // the default holds every picture one refresh more
                [link addToRunLoop:NSRunLoop.currentRunLoop forMode:NSDefaultRunLoopMode];
                {
                    std::lock_guard lock(s->mutex);
                    s->loop = CFRunLoopGetCurrent();
                    CFRetain(s->loop);
                }
                while (!s->stop)
                    CFRunLoopRunInMode(kCFRunLoopDefaultMode, 0.25, false);
                target.step = nullptr;
                [link invalidate];
            }
        });
    }
    void finish(bool closing) {
        generate = false;
        g_generating = 0;
        g_shown_fps = 0;
        stop = true;
        {
            std::lock_guard lock(mutex);
            if (loop)
                CFRunLoopStop(loop);
        }
        if (thread.joinable())
            thread.join();
        {
            std::lock_guard lock(mutex);
            if (loop) {
                CFRelease(loop);
                loop = nullptr;
            }
        }
        if (closing)
            for (id o : observers)
                [NSNotificationCenter.defaultCenter removeObserver:o];
    }
};

std::shared_ptr<FrameOutput> FrameOutput::create(id<MTLDevice> device, id<MTLCommandQueue> queue,
                                                 CAMetalLayer *layer, int w, int h) {
    const char *g = getenv("RECOMP_SSSS_FRAMEGEN"), *e = getenv("RECOMP_SSSS_HDR");
    bool generate = g && *g == '1', hdr = e && *e == '1';
    if (!generate && !hdr)
        return nullptr;
    const NSInteger hz = UIScreen.mainScreen.maximumFramesPerSecond;
    const double room = UIScreen.mainScreen.potentialEDRHeadroom;
    if (generate && hz < 110) {
        fprintf(stderr, "SSSS_FRAMEGEN_UNAVAILABLE display=%ldHz\n", (long)hz);
        generate = false;
    }
    if (hdr && room <= 1.05) {
        fprintf(stderr, "SSSS_HDR_UNAVAILABLE headroom=%.2f\n", room);
        hdr = false;
    }
    if (!generate && !hdr)
        return nullptr;
    auto s = std::make_shared<State>();
    s->device = device;
    s->queue = queue;
    s->layer = layer;
    s->w = w;
    s->h = h;
    s->hdr = hdr;
    s->encoder = std::make_unique<FrameEncoder>(device);
    if (!s->encoder->ok())
        return nullptr; // already reported; the plain path still works
    if (hdr) {
        layer.pixelFormat = MTLPixelFormatRGBA16Float;
        CGColorSpaceRef space = CGColorSpaceCreateWithName(kCGColorSpaceExtendedLinearDisplayP3);
        layer.colorspace = space;
        CGColorSpaceRelease(space);
        layer.wantsExtendedDynamicRangeContent = YES;
    }
    if (generate) {
        s->own = [device newCommandQueue];
        s->own.label = @"ssss display";
        std::weak_ptr<State> weak = s;
        NSNotificationCenter *center = NSNotificationCenter.defaultCenter;
        s->observers.push_back([center
            addObserverForName:UIApplicationWillResignActiveNotification
                        object:nil
                         queue:nil
                    usingBlock:^(NSNotification *) {
                      if (auto p = weak.lock())
                          p->active = false;
                    }]);
        s->observers.push_back([center
            addObserverForName:UIApplicationDidBecomeActiveNotification
                        object:nil
                         queue:nil
                    usingBlock:^(NSNotification *) {
                      if (auto p = weak.lock()) {
                          p->last_step = CACurrentMediaTime();
                          p->active = true;
                      }
                    }]);
        s->start();
    }
    fprintf(stderr, "SSSS_FRAME_OUTPUT generate=%d hdr=%d display=%ldHz headroom=%.2f size=%dx%d\n",
            generate, hdr, (long)hz, room, w, h);
    auto out = std::shared_ptr<FrameOutput>(new FrameOutput);
    out->s_ = s;
    return out;
}
FrameOutput::~FrameOutput() {
    if (s_)
        s_->finish(true);
}
void FrameOutput::resize(int w, int h) {
    std::lock_guard lock(s_->mutex);
    s_->w = w;
    s_->h = h;
}
id<MTLTexture> FrameOutput::acquire() {
    return s_->acquire();
}
void FrameOutput::release(id<MTLTexture> t) {
    std::lock_guard lock(s_->mutex);
    s_->unuse(t);
}
void FrameOutput::present(id<MTLCommandBuffer> cb, id<MTLTexture> t,
                          std::function<void(double)> presented) {
    s_->present(cb, t, std::move(presented));
}
} // namespace gpu
#else
namespace gpu {
// The phone's display path. The Mac build of CI runs FrameEncoder alone.
struct FrameOutput::State {};
std::shared_ptr<FrameOutput> FrameOutput::create(id<MTLDevice>, id<MTLCommandQueue>, CAMetalLayer *,
                                                 int, int) {
    return nullptr;
}
FrameOutput::~FrameOutput() = default;
void FrameOutput::resize(int, int) {}
id<MTLTexture> FrameOutput::acquire() {
    return nil;
}
void FrameOutput::release(id<MTLTexture>) {}
void FrameOutput::present(id<MTLCommandBuffer>, id<MTLTexture>, std::function<void(double)>) {}
} // namespace gpu
#endif
