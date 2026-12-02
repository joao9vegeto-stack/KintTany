#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#include <dispatch/dispatch.h>
#include <rex/logging.h>
#include <atomic>
#include <cstdint>

namespace {
std::atomic<int> probe_status{0}; // idle, running, passed, failed
std::atomic<double> probe_gpu_ms{0.0};
}
extern "C" int xowue2ios_metal_probe_status() {
  return probe_status.load(std::memory_order_acquire);
}
extern "C" double xowue2ios_metal_probe_gpu_ms() {
  return probe_gpu_ms.load(std::memory_order_relaxed);
}

// Native scaler building block. Caller must own both textures, ensure
// completion of prior writes and encode on the correct Metal command queue.
@interface WolverineSpatialPass : NSObject
@property(nonatomic,strong) id<MTLFXSpatialScaler> scaler;
- (instancetype)initWithDevice:(id<MTLDevice>)device
    width:(NSUInteger)width height:(NSUInteger)height
    outputWidth:(NSUInteger)outputWidth outputHeight:(NSUInteger)outputHeight
    format:(MTLPixelFormat)format;
- (BOOL)encode:(id<MTLCommandBuffer>)command input:(id<MTLTexture>)input
    output:(id<MTLTexture>)output;
@end
@implementation WolverineSpatialPass
- (instancetype)initWithDevice:(id<MTLDevice>)device
    width:(NSUInteger)width height:(NSUInteger)height
    outputWidth:(NSUInteger)outputWidth outputHeight:(NSUInteger)outputHeight
    format:(MTLPixelFormat)format {
  if (!(self=[super init])) return nil;
  if (!device || !width || !height || outputWidth<width || outputHeight<height) return nil;
  MTLFXSpatialScalerDescriptor* d=[MTLFXSpatialScalerDescriptor new];
  d.inputWidth=width;d.inputHeight=height;
  d.outputWidth=outputWidth;d.outputHeight=outputHeight;
  d.colorTextureFormat=format;d.outputTextureFormat=format;
  d.colorProcessingMode=MTLFXSpatialScalerColorProcessingModePerceptual;
  self.scaler=[d newSpatialScalerWithDevice:device];
  return self.scaler?self:nil;
}
- (BOOL)encode:(id<MTLCommandBuffer>)command input:(id<MTLTexture>)input
    output:(id<MTLTexture>)output {
  id<MTLFXSpatialScaler> s=self.scaler;
  if (!command || !input || !output || !s || input==output ||
      input.device!=output.device ||
      input.width!=s.inputWidth || input.height!=s.inputHeight ||
      output.width!=s.outputWidth || output.height!=s.outputHeight ||
      input.pixelFormat!=s.colorTextureFormat || output.pixelFormat!=s.outputTextureFormat ||
      (input.usage&s.colorTextureUsage)!=s.colorTextureUsage ||
      (output.usage&s.outputTextureUsage)!=s.outputTextureUsage) return NO;
  s.colorTexture=input;s.outputTexture=output;
  [s encodeToCommandBuffer:command];
  return YES;
}
@end

extern "C" void xowue2ios_metal_probe() {
  if(probe_status.exchange(1,std::memory_order_acq_rel)==1) return;
  probe_gpu_ms.store(0.0,std::memory_order_relaxed);
  dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0), ^{
    @autoreleasepool {
      id<MTLDevice> device=MTLCreateSystemDefaultDevice();
      if (!device) { REXLOG_WARN("Wolverine native Metal probe: device unavailable");probe_status.store(3,std::memory_order_release);return; }
      constexpr NSUInteger w=320,h=180,W=640,H=360;
      constexpr MTLPixelFormat f=MTLPixelFormatRGBA8Unorm;
      WolverineSpatialPass* pass=[[WolverineSpatialPass alloc] initWithDevice:device
          width:w height:h outputWidth:W outputHeight:H format:f];
      if (!pass) { REXLOG_WARN("Wolverine MetalFX probe: spatial scaler unavailable");probe_status.store(3,std::memory_order_release);return; }
      MTLTextureDescriptor* a=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:w height:h mipmapped:NO];
      a.storageMode=MTLStorageModePrivate;a.usage=pass.scaler.colorTextureUsage|MTLTextureUsageRenderTarget;
      MTLTextureDescriptor* b=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:W height:H mipmapped:NO];
      b.storageMode=MTLStorageModePrivate;b.usage=pass.scaler.outputTextureUsage;
      id<MTLTexture> input=[device newTextureWithDescriptor:a],output=[device newTextureWithDescriptor:b];
      id<MTLCommandQueue> queue=[device newCommandQueue];
      id<MTLCommandBuffer> command=[queue commandBuffer];
      if(!input||!output||!command){REXLOG_WARN("Wolverine MetalFX probe: allocation failed");probe_status.store(3,std::memory_order_release);return;}
      MTLRenderPassDescriptor* rp=[MTLRenderPassDescriptor renderPassDescriptor];
      rp.colorAttachments[0].texture=input;
      rp.colorAttachments[0].loadAction=MTLLoadActionClear;
      rp.colorAttachments[0].storeAction=MTLStoreActionStore;
      rp.colorAttachments[0].clearColor=MTLClearColorMake(0.25,0.5,0.75,1);
      id<MTLRenderCommandEncoder> e=[command renderCommandEncoderWithDescriptor:rp];
      if(!e){REXLOG_WARN("Wolverine native Metal probe: render encoder failed");probe_status.store(3,std::memory_order_release);return;}
      [e endEncoding];
      if(![pass encode:command input:input output:output]){
        REXLOG_WARN("Wolverine MetalFX probe: texture contract rejected");
        probe_status.store(3,std::memory_order_release);return;
      }
      // Read back one pixel from the scaled output to verify actual data flow.
      id<MTLBuffer> read=[device newBufferWithLength:256 options:MTLResourceStorageModeShared];
      id<MTLBlitCommandEncoder> blit=[command blitCommandEncoder];
      if(!read||!blit){REXLOG_WARN("Wolverine MetalFX probe: readback failed");probe_status.store(3,std::memory_order_release);return;}
      [blit copyFromTexture:output sourceSlice:0 sourceLevel:0
          sourceOrigin:MTLOriginMake(W/2,H/2,0) sourceSize:MTLSizeMake(1,1,1)
          toBuffer:read destinationOffset:0 destinationBytesPerRow:256 destinationBytesPerImage:256];
      [blit endEncoding];
      [command addCompletedHandler:^(id<MTLCommandBuffer> cb){
        const bool completed=cb.status==MTLCommandBufferStatusCompleted;
        const auto* p=completed?static_cast<const uint8_t*>(read.contents):nullptr;
        // The clear is nonblack and opaque. Verify output reached the buffer,
        // without assuming an exact color conversion in perceptual mode.
        const bool ok=p && p[3]>=240 && (p[0]||p[1]||p[2]);
        const double gpu_ms=completed?(cb.GPUEndTime-cb.GPUStartTime)*1000.0:0.0;
        probe_gpu_ms.store(gpu_ms,std::memory_order_relaxed);
        REXLOG_INFO("Wolverine MetalFX probe: completed={} verified={} error={} pixel={},{},{},{} GPU_ms={:.3f}",
            completed,ok,long(cb.error.code),p?int(p[0]):-1,p?int(p[1]):-1,
            p?int(p[2]):-1,p?int(p[3]):-1,gpu_ms);
        probe_status.store(ok?2:3,std::memory_order_release);
        (void)pass;(void)input;(void)output;
      }];
      [command commit];
    }
  });
}
