#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <MetalFX/MetalFX.h>
#include <dispatch/dispatch.h>
#include <rex/logging.h>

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
  dispatch_async(dispatch_get_global_queue(QOS_CLASS_UTILITY,0), ^{
    @autoreleasepool {
      id<MTLDevice> device=MTLCreateSystemDefaultDevice();
      if (!device) { REXLOG_WARN("Wolverine native Metal probe: device unavailable");return; }
      constexpr NSUInteger w=320,h=180,W=640,H=360;
      constexpr MTLPixelFormat f=MTLPixelFormatRGBA8Unorm;
      WolverineSpatialPass* pass=[[WolverineSpatialPass alloc] initWithDevice:device
          width:w height:h outputWidth:W outputHeight:H format:f];
      if (!pass) { REXLOG_WARN("Wolverine MetalFX probe: spatial scaler unavailable");return; }
      MTLTextureDescriptor* a=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:w height:h mipmapped:NO];
      a.storageMode=MTLStorageModePrivate;a.usage=pass.scaler.colorTextureUsage|MTLTextureUsageRenderTarget;
      MTLTextureDescriptor* b=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:f width:W height:H mipmapped:NO];
      b.storageMode=MTLStorageModePrivate;b.usage=pass.scaler.outputTextureUsage;
      id<MTLTexture> input=[device newTextureWithDescriptor:a],output=[device newTextureWithDescriptor:b];
      id<MTLCommandQueue> queue=[device newCommandQueue];
      id<MTLCommandBuffer> command=[queue commandBuffer];
      if(!input||!output||!command){REXLOG_WARN("Wolverine MetalFX probe: allocation failed");return;}
      MTLRenderPassDescriptor* rp=[MTLRenderPassDescriptor renderPassDescriptor];
      rp.colorAttachments[0].texture=input;
      rp.colorAttachments[0].loadAction=MTLLoadActionClear;
      rp.colorAttachments[0].storeAction=MTLStoreActionStore;
      rp.colorAttachments[0].clearColor=MTLClearColorMake(0.25,0.5,0.75,1);
      id<MTLRenderCommandEncoder> e=[command renderCommandEncoderWithDescriptor:rp];
      if(!e){REXLOG_WARN("Wolverine native Metal probe: render encoder failed");return;}
      [e endEncoding];
      if(![pass encode:command input:input output:output]){
        REXLOG_WARN("Wolverine MetalFX probe: texture contract rejected");return;
      }
      // Read back one pixel from the scaled output to verify actual data flow.
      id<MTLBuffer> read=[device newBufferWithLength:256 options:MTLResourceStorageModeShared];
      id<MTLBlitCommandEncoder> blit=[command blitCommandEncoder];
      if(!read||!blit){REXLOG_WARN("Wolverine MetalFX probe: readback failed");return;}
      [blit copyFromTexture:output sourceSlice:0 sourceLevel:0
          sourceOrigin:MTLOriginMake(W/2,H/2,0) sourceSize:MTLSizeMake(1,1,1)
          toBuffer:read destinationOffset:0 destinationBytesPerRow:256 destinationBytesPerImage:256];
      [blit endEncoding];
      [command addCompletedHandler:^(id<MTLCommandBuffer> cb){
        const auto* p=static_cast<const uint8_t*>(read.contents);
        REXLOG_INFO("Wolverine MetalFX probe: completed={} error={} pixel={},{},{},{} GPU_ms={:.3f}",
            cb.status==MTLCommandBufferStatusCompleted,long(cb.error.code),
            int(p[0]),int(p[1]),int(p[2]),int(p[3]),
            (cb.GPUEndTime-cb.GPUStartTime)*1000.0);
        (void)pass;(void)input;(void)output;
      }];
      [command commit];
    }
  });
}
