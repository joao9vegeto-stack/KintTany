// Runs the production FrameEncoder on a real Metal device (CI Mac) and compares
// the picture it makes with the true one. Timings are those of the CI's GPU.
#include "frame_output.h"
#import <Foundation/Foundation.h>
#include <cmath>
#include <cstdio>
#include <vector>
static float noise(float x, float y, int seed) {
    auto h = [&](int a, int b) { uint32_t n = uint32_t(a) * 374761393u + uint32_t(b) * 668265263u + uint32_t(seed) * 69069u; n = (n ^ (n >> 13)) * 1274126177u; return float((n ^ (n >> 16)) & 1023) / 1023.f; };
    const int a = (int)std::floor(x), b = (int)std::floor(y); const float u = x - a, v = y - b;
    return (h(a, b) * (1 - u) + h(a + 1, b) * u) * (1 - v) + (h(a, b + 1) * (1 - u) + h(a + 1, b + 1) * u) * v;
}
static const int W = 2622, H = 1206;
static std::vector<uint8_t> scene(float t, int other = 0) {
    std::vector<uint8_t> o(size_t(W) * H * 4);
    for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
        float r = noise((x + 60 * t) / 83.f, y / 69.f, 1 + other) * .6f, g = noise((x + 60 * t) / 33.f, (y + 9 * t) / 41.f, 2 + other) * .6f, b = other ? .7f : .2f;
        const float cx = 1200 + 80 * t, cy = 700 - 24 * t;
        if (std::fabs(x - cx) < 150 && std::fabs(y - cy) < 300) { r = .5f + .5f * noise((x - cx) / 23.f, (y - cy) / 23.f, 5); g = r * .7f; b = .1f; }
        if (y > 60 && y < 90 && x > 200 && x < 2400) { r = (x / 7) * (x / 7) % 11 < 3; g = .9f; b = .2f; }
        uint8_t *p = &o[(size_t(y) * W + x) * 4]; p[0] = b * 255 + .5f; p[1] = g * 255 + .5f; p[2] = r * 255 + .5f; p[3] = 255;
    }
    return o;
}
static double psnr(const std::vector<uint8_t> &a, const std::vector<uint8_t> &b) {
    double s = 0; for (size_t i = 0; i < a.size(); ++i) { const double d = (a[i] - b[i]) / 255.; s += d * d; }
    return -10 * std::log10(s / (a.size() * .75) + 1e-12);
}
int main(int argc, char **argv) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) { fprintf(stderr, "SSSS_FRAME_OUTPUT_METAL no device\n"); return 1; }
        id<MTLCommandQueue> queue = [device newCommandQueue];
        gpu::FrameEncoder encoder(device);
        if (!encoder.ok()) return 1;
        auto texture = [&](MTLPixelFormat f, const std::vector<uint8_t> *data) {
            MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:W height:H mipmapped:NO];
            d.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget; d.storageMode = MTLStorageModeShared;
            id<MTLTexture> t = [device newTextureWithDescriptor:d];
            if (data) [t replaceRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0 withBytes:data->data() bytesPerRow:W * 4];
            return t;
        };
        const auto a = scene(0), b = scene(.5f), c = scene(1), z = scene(1, 9);
        id<MTLTexture> ta = texture(MTLPixelFormatBGRA8Unorm, &a), tc = texture(MTLPixelFormatBGRA8Unorm, &c), tz = texture(MTLPixelFormatBGRA8Unorm, &z);
        id<MTLTexture> out = texture(MTLPixelFormatBGRA8Unorm, nullptr), wide = texture(MTLPixelFormatRGBA16Float, nullptr);
        double ms = 0;
        auto make = [&](id<MTLTexture> x, id<MTLTexture> y, float phase, float peak, id<MTLTexture> to) {
            id<MTLCommandBuffer> cb = [queue commandBuffer];
            if (phase > 0) encoder.match(cb, x, y);
            encoder.draw(cb, x, y, phase, peak, to); [cb commit]; [cb waitUntilCompleted];
            ms = (cb.GPUEndTime - cb.GPUStartTime) * 1e3;
            if (cb.error) fprintf(stderr, "SSSS_FRAME_OUTPUT_METAL %s\n", cb.error.localizedDescription.UTF8String);
            std::vector<uint8_t> r(a.size());
            if (to == out) [out getBytes:r.data() bytesPerRow:W * 4 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
            return r;
        };
        int failed = 0; auto check = [&](bool ok, const char *what) { if (!ok) { ++failed; fprintf(stderr, "FAILED %s\n", what); } };
        make(ta, tc, .5f, 0, out); const auto o = make(ta, tc, .5f, 0, out); const double both = ms;
        auto fade = a; for (size_t i = 0; i < a.size(); ++i) fade[i] = (a[i] + c[i]) / 2;
        const double made = psnr(o, b), mixed = psnr(fade, b);
        printf("generated %.2f dB, cross-fade %.2f dB, GPU %.2f ms on %s\n", made, mixed, both, device.name.UTF8String);
        check(made > mixed + 5, "the generated picture beats a cross-fade");
        const auto later = scene(1.5f); const auto on = make(ta, tc, 1.5f, 0, out); const double ahead = psnr(on, later), again = psnr(c, later);
        printf("ahead %.2f dB, newest repeated %.2f dB, GPU %.2f ms\n", ahead, again, ms); check(ahead > again + 4, "the picture ahead beats showing the newest twice");
        int bar = 0; for (int y = 64; y < 86; ++y) for (int x = 210; x < 2390; ++x) for (int k = 0; k < 3; ++k) { const size_t i = (size_t(y) * W + x) * 4 + k; bar += std::abs(o[i] - b[i]) > 3; }
        printf("changed values in the fixed bar: %d\n", bar); check(bar == 0, "the fixed bar stays exact");
        check(psnr(make(ta, tz, .4f, 0, out), a) > 50, "a cut keeps the older scene"); check(psnr(make(ta, tz, .6f, 0, out), z) > 50, "then shows the new one");
        check(psnr(make(tc, tc, 0, 0, out), c) > 50, "the game's own picture is unchanged");
        make(tc, tc, 0, 3, wide); std::vector<__fp16> h(size_t(W) * H * 4); [wide getBytes:h.data() bytesPerRow:W * 8 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
        float top = 0; for (size_t i = 0; i < h.size(); ++i) if (i % 4 != 3) top = std::max(top, (float)h[i]);
        printf("HDR brightest value %.2f\n", top); check(top > 2 && top < 3.01f, "HDR goes above white and not beyond the peak");
        if (argc > 1) { // the launcher's sky, at a phone's size
            NSError *error = nil; id<MTLLibrary> lib = nil;
            NSString *source = [NSString stringWithContentsOfFile:[NSString stringWithUTF8String:argv[1]] encoding:NSUTF8StringEncoding error:&error];
            if (source) lib = [device newLibraryWithSource:source options:nil error:&error];
            MTLRenderPipelineDescriptor *d = [MTLRenderPipelineDescriptor new];
            d.vertexFunction = [lib newFunctionWithName:@"cosmos_vertex"]; d.fragmentFunction = [lib newFunctionWithName:@"cosmos_fragment"];
            d.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
            id<MTLRenderPipelineState> sky = lib ? [device newRenderPipelineStateWithDescriptor:d error:&error] : nil;
            if (!sky) fprintf(stderr, "cosmos.metal: %s\n", error.localizedDescription.UTF8String);
            check(sky != nil, "the launcher sky compiles");
            if (sky) {
                const std::vector<uint8_t> empty(a.size(), 0); id<MTLTexture> page = texture(MTLPixelFormatBGRA8Unorm, &empty);
                float look[16] = {float(W), float(H), 12.5f, 0, .5f, .5f, 99, 0, 1, 0, 1, 0, .5f, .4f, .2f, 1};
                MTLTextureDescriptor *less = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm width:W / 6 height:H / 6 mipmapped:NO];
                less.usage = MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget; less.storageMode = MTLStorageModePrivate;
                id<MTLTexture> gas = [device newTextureWithDescriptor:less];
                MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
                pass.colorAttachments[0].loadAction = MTLLoadActionDontCare; pass.colorAttachments[0].storeAction = MTLStoreActionStore;
                id<MTLCommandBuffer> cb;
                for (int again = 0; again < 2; ++again) { // the first time includes what the driver puts off
                    cb = [queue commandBuffer];
                    for (int full = 0; full < 2; ++full) { // the gas, then everything over it
                        pass.colorAttachments[0].texture = full ? out : gas; look[15] = full ? 0 : 1;
                        id<MTLRenderCommandEncoder> e = [cb renderCommandEncoderWithDescriptor:pass];
                        [e setRenderPipelineState:sky]; [e setFragmentBytes:look length:sizeof look atIndex:0];
                        [e setFragmentTexture:page atIndex:0]; [e setFragmentTexture:full ? gas : page atIndex:1];
                        [e drawPrimitives:MTLPrimitiveTypeTriangleStrip vertexStart:0 vertexCount:4]; [e endEncoding];
                    }
                    [cb commit]; [cb waitUntilCompleted];
                }
                std::vector<uint8_t> r(a.size()); [out getBytes:r.data() bytesPerRow:W * 4 fromRegion:MTLRegionMake2D(0, 0, W, H) mipmapLevel:0];
                double sum = 0; int brightest = 0; for (size_t i = 0; i < r.size(); i += 4) { sum += r[i]; brightest = std::max(brightest, int(r[i])); }
                printf("launcher sky %.2f ms, mean blue %.1f, brightest %d\n", (cb.GPUEndTime - cb.GPUStartTime) * 1e3, sum / (r.size() / 4), brightest);
                check(!cb.error && brightest > 120 && sum / (r.size() / 4) > 8, "the launcher sky draws");
            }
        }
        printf("SSSS_FRAME_OUTPUT_METAL_TEST failures=%d\n", failed); return failed != 0;
    }
}
