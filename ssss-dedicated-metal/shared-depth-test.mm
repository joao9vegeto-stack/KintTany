#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#include <cstdio>
#include <cstdlib>
static void require(bool ok,const char*what){if(!ok){fprintf(stderr,"SSSS_SHARED_DEPTH_TEST_FAILED %s\n",what);exit(1);}}
int main(){
 @autoreleasepool {
    id<MTLDevice> dev=MTLCreateSystemDefaultDevice();require(dev!=nil,"device");
    id<MTLCommandQueue> queue=[dev newCommandQueue];require(queue!=nil,"queue");
    MTLTextureDescriptor* cd=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm width:64 height:64 mipmapped:NO];
    cd.storageMode=MTLStorageModeShared;cd.usage=MTLTextureUsageRenderTarget;
    id<MTLTexture> large=[dev newTextureWithDescriptor:cd];
    cd.width=32;cd.height=32;id<MTLTexture> small=[dev newTextureWithDescriptor:cd];
    MTLTextureDescriptor* dd=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatDepth32Float_Stencil8 width:64 height:64 mipmapped:NO];
    dd.storageMode=MTLStorageModePrivate;dd.usage=MTLTextureUsageRenderTarget;
    id<MTLTexture> depth=[dev newTextureWithDescriptor:dd];
    require(large&&small&&depth,"textures");
    NSString* source=@"#include <metal_stdlib>\nusing namespace metal;\nstruct V{float4 pos [[position]];};\nvertex V vs(uint i [[vertex_id]],constant float &z [[buffer(0)]]){const float2 p[3]={float2(-1,-1),float2(3,-1),float2(-1,3)};V v;v.pos=float4(p[i],z,1);return v;}\nfragment float4 fs(constant float4 &c [[buffer(0)]]){return c;}\n";
    NSError* error=nil;
    id<MTLLibrary> lib=[dev newLibraryWithSource:source options:nil error:&error];
    if(!lib)fprintf(stderr,"%s\n",error.localizedDescription.UTF8String);
    require(lib!=nil,"shader library");
    MTLRenderPipelineDescriptor* pd=[MTLRenderPipelineDescriptor new];
    pd.vertexFunction=[lib newFunctionWithName:@"vs"];pd.fragmentFunction=[lib newFunctionWithName:@"fs"];
    pd.colorAttachments[0].pixelFormat=MTLPixelFormatBGRA8Unorm;
    pd.depthAttachmentPixelFormat=MTLPixelFormatDepth32Float_Stencil8;
    pd.stencilAttachmentPixelFormat=MTLPixelFormatDepth32Float_Stencil8;
    id<MTLRenderPipelineState> pipeline=[dev newRenderPipelineStateWithDescriptor:pd error:&error];
    if(!pipeline)fprintf(stderr,"%s\n",error.localizedDescription.UTF8String);
    require(pipeline!=nil,"pipeline");
    MTLDepthStencilDescriptor* ds=[MTLDepthStencilDescriptor new];ds.depthCompareFunction=MTLCompareFunctionLess;ds.depthWriteEnabled=YES;
    id<MTLDepthStencilState> state=[dev newDepthStencilStateWithDescriptor:ds];require(state!=nil,"depth state");
    id<MTLCommandBuffer> cmd=[queue commandBuffer];
    auto pass=[&](id<MTLTexture> color,bool clear_depth,bool draw,float z,const float*rgba){
        MTLRenderPassDescriptor* rp=[MTLRenderPassDescriptor renderPassDescriptor];
        rp.colorAttachments[0].texture=color;rp.colorAttachments[0].loadAction=MTLLoadActionClear;
        rp.colorAttachments[0].clearColor=MTLClearColorMake(0,0,0,1);rp.colorAttachments[0].storeAction=MTLStoreActionStore;
        rp.depthAttachment.texture=depth;rp.depthAttachment.loadAction=clear_depth?MTLLoadActionClear:MTLLoadActionLoad;
        rp.depthAttachment.clearDepth=.75;rp.depthAttachment.storeAction=MTLStoreActionStore;
        rp.stencilAttachment.texture=depth;rp.stencilAttachment.loadAction=clear_depth?MTLLoadActionClear:MTLLoadActionLoad;
        rp.stencilAttachment.clearStencil=0;rp.stencilAttachment.storeAction=MTLStoreActionStore;
        rp.renderTargetWidth=color.width;rp.renderTargetHeight=color.height;
        id<MTLRenderCommandEncoder> enc=[cmd renderCommandEncoderWithDescriptor:rp];require(enc!=nil,"encoder");
        if(draw){
            [enc setRenderPipelineState:pipeline];[enc setDepthStencilState:state];
            [enc setVertexBytes:&z length:sizeof z atIndex:0];[enc setFragmentBytes:rgba length:16 atIndex:0];
            [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        }
        [enc endEncoding];
    };
    const float red[]={1,0,0,1},green[]={0,1,0,1};
    pass(large,true,false,0,red);
    pass(small,false,true,.5,red);
    pass(large,false,true,.625,green);
    [cmd commit];[cmd waitUntilCompleted];
    if(cmd.error)fprintf(stderr,"%s\n",cmd.error.localizedDescription.UTF8String);
    require(cmd.status==MTLCommandBufferStatusCompleted,"actual GPU completion");
    unsigned char inside[4]={},outside[4]={},written[4]={};
    [small getBytes:written bytesPerRow:4 fromRegion:MTLRegionMake2D(10,10,1,1) mipmapLevel:0];
    [large getBytes:inside bytesPerRow:4 fromRegion:MTLRegionMake2D(10,10,1,1) mipmapLevel:0];
    [large getBytes:outside bytesPerRow:4 fromRegion:MTLRegionMake2D(48,48,1,1) mipmapLevel:0];
    require(written[2]>240&&written[1]<16,"small pass real red");
    require(inside[0]<16&&inside[1]<16&&inside[2]<16,"retained small-pass depth rejects green");
    require(outside[1]>240&&outside[0]<16&&outside[2]<16,"outside retains large-pass depth");
    puts("SSSS_SHARED_DEPTH_GPU_TEST_OK real shared depth preserved across 64x64 and 32x32 passes");
 }
}
