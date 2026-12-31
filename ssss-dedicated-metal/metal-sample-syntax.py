"""Extract and compile the exact prepared Metal sampling helper.
The portable extraction check runs before expensive Apple work. The Apple
SDK checks still compile the same unmodified helper with ARC on both SDKs.
"""
import argparse,pathlib,re,subprocess,tempfile

def extract_helper(s):
    # Match the helper itself and its class-indented closing brace. Never
    # depend on the next method's signature, parameters or implementation.
    matches=list(re.finditer(
        r"(?ms)^    id<MTLTexture>[ \t]+ssss_sample_view\([^\n]*\)[ \t]*\{.*?^    \}[ \t]*$",
        s))
    if len(matches)!=1:
        raise RuntimeError(f"Expected exactly one complete ssss_sample_view definition, found {len(matches)}")
    helper=matches[0].group(0)+"\n"
    for token in ("if(srgb)t.srgb_sample=view;", "else t.linear_sample=view;",
                  "return view?view:tex;"):
        if token not in helper:
            raise RuntimeError("Sampling helper contract changed: "+token)
    if re.search(r"id\s*<\s*MTLTexture\s*>\s*&",helper):
        raise RuntimeError("Sampling helper contains an unqualified ARC reference")
    return helper

def check_extraction(s):
    helper=extract_helper(s)
    # Exercise the exact helper against both historical sampler signatures
    # and an unrelated following method; the extraction must be identical.
    for tail in ("    id<MTLSamplerState> sampler(const uint32_t *st) {",
                 "    id<MTLSamplerState> sampler(const uint32_t *st,bool comparison=false) {",
                 "    void unrelated_method() {"):
        if extract_helper(helper+tail+"\n        return;\n    }\n")!=helper:
            raise RuntimeError("Sampling helper extraction depends on following method")
    for invalid in ("",helper+helper,helper.replace("else t.linear_sample=view;","else view=nil;")):
        try:extract_helper(invalid)
        except RuntimeError:continue
        raise RuntimeError("Invalid sampling helper accepted")
    print("SSSS_METAL_SAMPLE_EXTRACTION_OK exact prepared helper and 6 regression cases",flush=True)
    return helper

def check_bc(s,kit):
    matches=list(re.finditer(r"(?ms)^    static bool ssss_decode_bc\([^\n]*\)\{.*?^    \}[ \t]*$",s))
    if len(matches)!=1:raise RuntimeError("Expected one prepared BC decoder")
    with tempfile.TemporaryDirectory() as d:
        src=pathlib.Path(d)/"bc.cpp";exe=pathlib.Path(d)/"bc"
        src.write_text('#include "host/gpu/d3d9_common.h"\n#include <algorithm>\n#include <cstdio>\n#include <cassert>\n'+matches[0].group(0)+r'''
int main(){
    uint8_t blocks[48]={};
    auto put=[&](unsigned i,uint16_t color){blocks[i]=color&255;blocks[i+1]=color>>8;};
    put(0,0xf800);put(8,0x07e0);put(24,0x001f);put(32,0xffff);
    std::vector<uint8_t>out,tight;
    assert(ssss_decode_bc(blocks,5,5,24,d9gpu::FMT_DXT1,out));
    assert(out.size()==100);
    auto px=[&](unsigned x,unsigned y,unsigned b,unsigned g,unsigned r){
        auto*p=out.data()+(y*5+x)*4;
        assert(p[0]==b&&p[1]==g&&p[2]==r&&p[3]==255);
    };
    px(0,0,0,0,255);px(4,0,0,255,0);px(0,4,255,0,0);px(4,4,255,255,255);
    uint8_t packed[32];memcpy(packed,blocks,16);memcpy(packed+16,blocks+24,16);
    assert(ssss_decode_bc(packed,5,5,16,d9gpu::FMT_DXT1,tight)&&out==tight);
    assert(!ssss_decode_bc(blocks,5,5,15,d9gpu::FMT_DXT1,tight));
    uint8_t dxt5[16]={128,0,0,0,0,0,0,0,0,0xf8,0,0,0,0,0,0};
    assert(ssss_decode_bc(dxt5,4,4,16,d9gpu::FMT_DXT5,out));
    assert(out.size()==64&&out[0]==0&&out[1]==0&&out[2]==255&&out[3]==128);
    std::puts("SSSS_BC_DECODE_OK padded rows, edge blocks and DXT5 alpha");
}
''')
        subprocess.run(["c++","-std=c++17","-O2","-I",str(kit.resolve()),str(src),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)

def check_gpu(helper):
    with tempfile.TemporaryDirectory() as d:
        src=pathlib.Path(d)/"sample-pixels.mm";exe=pathlib.Path(d)/"sample-pixels"
        src.write_text("#import <Foundation/Foundation.h>\n#import <Metal/Metal.h>\n#include <cstdio>\n#include <cstdint>\n#include <cmath>\n#include <cstdlib>\nstruct Tex { struct {uint32_t format;} desc; id<MTLTexture> texture=nil,linear_sample=nil,srgb_sample=nil; bool cube=false; };\n"+helper+r'''
static void require(bool ok,const char*what){if(!ok){fprintf(stderr,"SSSS_SAMPLE_GPU_FAIL %s\n",what);exit(1);}}
int main(){@autoreleasepool{
    id<MTLDevice> dev=MTLCreateSystemDefaultDevice();require(dev!=nil,"device");
    id<MTLCommandQueue> q=[dev newCommandQueue];require(q!=nil,"queue");
    NSError*err=nil;
    NSString*code=@"#include <metal_stdlib>\nusing namespace metal;\nkernel void probe(texture2d<float> t [[texture(0)]], device float4* o [[buffer(0)]]){constexpr sampler s(coord::normalized,address::clamp_to_edge,filter::nearest);o[0]=t.sample(s,float2(.5,.5),level(0));}";
    id<MTLLibrary> lib=[dev newLibraryWithSource:code options:nil error:&err];
    if(!lib)fprintf(stderr,"%s\n",err.localizedDescription.UTF8String);
    require(lib!=nil,"library");
    id<MTLComputePipelineState> ps=[dev newComputePipelineStateWithFunction:[lib newFunctionWithName:@"probe"] error:&err];
    require(ps!=nil,"pipeline");
    auto check=[&](uint32_t fmt,MTLPixelFormat pf,const void*bytes,NSUInteger stride,const float*want){
        Tex t{};t.desc.format=fmt;
        auto*td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:pf width:1 height:1 mipmapped:NO];
        td.storageMode=MTLStorageModeShared;td.usage=MTLTextureUsageShaderRead|MTLTextureUsagePixelFormatView;
        if(fmt==28)td.swizzle=MTLTextureSwizzleChannelsMake(MTLTextureSwizzleZero,MTLTextureSwizzleZero,MTLTextureSwizzleZero,MTLTextureSwizzleAlpha);
        t.texture=[dev newTextureWithDescriptor:td];require(t.texture!=nil,"texture");
        [t.texture replaceRegion:MTLRegionMake2D(0,0,1,1) mipmapLevel:0 withBytes:bytes bytesPerRow:stride];
        id<MTLTexture> view=ssss_sample_view(t,false);require(view!=nil,"sample view");
        id<MTLBuffer> out=[dev newBufferWithLength:16 options:MTLResourceStorageModeShared];require(out!=nil,"readback");
        id<MTLCommandBuffer> cmd=[q commandBuffer];id<MTLComputeCommandEncoder> enc=[cmd computeCommandEncoder];
        [enc setComputePipelineState:ps];[enc setTexture:view atIndex:0];[enc setBuffer:out offset:0 atIndex:0];
        [enc dispatchThreadgroups:MTLSizeMake(1,1,1) threadsPerThreadgroup:MTLSizeMake(1,1,1)];
        [enc endEncoding];[cmd commit];[cmd waitUntilCompleted];
        if(cmd.error)fprintf(stderr,"%s\n",cmd.error.localizedDescription.UTF8String);
        require(cmd.status==MTLCommandBufferStatusCompleted,"GPU completion");
        const float*v=(const float*)out.contents;
        fprintf(stderr,"SSSS_SAMPLE_GPU_PIXEL fmt=%u actual=%.6f,%.6f,%.6f,%.6f expected=%.6f,%.6f,%.6f,%.6f\n",fmt,v[0],v[1],v[2],v[3],want[0],want[1],want[2],want[3]);
        for(int i=0;i<4;++i)require(std::isfinite(v[i])&&std::fabs(v[i]-want[i])<.006f,"D3D9 sample defaults");
    };
    float r32=.25f,rg32[]={.25f,.5f};uint16_t r16=0x3400,rg16[]={0x3400,0x3800};
    uint16_t lum16=32768;uint8_t a8=128,l8[]={128,128,128,255},xrgb[]={64,128,192,0};
    const float r[]={.25f,1,1,1},rg[]={.25f,.5f,1,1},l[]={.5f,.5f,.5f,1},a[]={0,0,0,.5f},x[]={192/255.f,128/255.f,64/255.f,1};
    check(114,MTLPixelFormatR32Float,&r32,4,r);
    check(111,MTLPixelFormatR16Float,&r16,2,r);
    check(115,MTLPixelFormatRG32Float,rg32,8,rg);
    check(112,MTLPixelFormatRG16Float,rg16,4,rg);
    check(81,MTLPixelFormatR16Unorm,&lum16,2,l);
    check(50,MTLPixelFormatBGRA8Unorm,l8,4,l);
    check(28,MTLPixelFormatA8Unorm,&a8,1,a);
    check(22,MTLPixelFormatBGRA8Unorm,xrgb,4,x);
    puts("SSSS_SAMPLE_GPU_PIXELS_OK eight production sampling formats");
}}
''')
        subprocess.run(["xcrun","--sdk","macosx","clang++","-std=c++17","-fobjc-arc","-O2",str(src),"-framework","Foundation","-framework","Metal","-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("kit",type=pathlib.Path)
    ap.add_argument("--extract-only",action="store_true")
    args=ap.parse_args()
    p=args.kit/"host/gpu/metal/d3d9_metal.mm"
    source=p.read_text()
    helper=check_extraction(source)
    check_bc(source,args.kit)
    if args.extract_only:return
    with tempfile.TemporaryDirectory() as d:
        src=pathlib.Path(d)/"sample-view.mm"
        src.write_text("#import <Metal/Metal.h>\n#include <cstdio>\n#include <cstdint>\nstruct Tex { struct {uint32_t format;} desc; id<MTLTexture> texture=nil,linear_sample=nil,srgb_sample=nil; bool cube=false; };\n"+helper)
        for sdk,target in (("macosx","arm64-apple-macos26.0"),("iphoneos","arm64-apple-ios26.0")):
            root=subprocess.check_output(["xcrun","--sdk",sdk,"--show-sdk-path"],text=True).strip()
            subprocess.run(["xcrun","--sdk",sdk,"clang++","-target",target,"-isysroot",root,"-std=c++17","-fobjc-arc","-fsyntax-only",str(src)],check=True)
            print("SSSS_METAL_SAMPLE_VIEW_ARC_OK",sdk,flush=True)
    check_gpu(helper)
if __name__=="__main__":main()
