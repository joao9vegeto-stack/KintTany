"""Build 19: real PS3 registers, sampled GPU framebuffer and draw diagnostics."""
from pathlib import Path
def rep(s,a,b,count=1):
    if s.count(a)!=count:raise RuntimeError("Render recovery seam changed: "+a[:160])
    return s.replace(a,b)
def apply(k):
    p=k/"dx/d3d9_pipeline.h";s=p.read_text()
    s=rep(s,"float pconst[32][4]","float pconst[224][4]")
    p.write_text(s)
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"std::min<uint32_t>(ps.max_const, 32)","std::min<uint32_t>(ps.max_const, 224)",2)
    s=rep(s,"write_registers(pl.pconst, 32,","write_registers(pl.pconst, 224,")
    s=rep(s,"limit=pixel?32u:256u;","limit=pixel?224u:256u;")
    s=rep(s,"unsigned maxreg=vertex?256:32;","unsigned maxreg=vertex?256:((t->version&0xffffu)>=0x0300u?224:32);")
    s=rep(s,"((t->version>>16)==0xfffe?256u:32u)","((t->version>>16)==0xfffe?256u:((t->version&0xffffu)>=0x0300u?224u:32u))")
    # The real setter previously returned success even for out-of-range registers.
    a="void Dev_SetPixelShaderConstantF(X86 *c) {\n    ComObj *dev = this_device9(c);\n    if (dev) {"
    s=rep(s,a,'''void Dev_SetPixelShaderConstantF(X86 *c) {
    ComObj *dev = this_device9(c);
    uint32_t start=arg(c,1),data=arg(c,2),count=arg(c,3);
    if(!dev||start>224||count>224-start||(count&&(data<0x10000u||!gm_valid(data,count*16u)))){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    if (dev) {''')
    p.write_text(s)
    p=k/"dx/d3d9_shader.cpp";s=p.read_text()
    p.write_text(rep(s,"p.max_const = p.pixel ? 32 : 256;","p.max_const = p.pixel ? (p.major>=3?224:32) : 256;"))
    p=k/"dx/d3d9_raster.cpp";s=p.read_text()
    p.write_text(rep(s,"if (i < 32)\n                memcpy(v.v, pl->pconst[i], sizeof v.v);","if (i < 224)\n                memcpy(v.v, pl->pconst[i], sizeof v.v);"))
    p=k/"dx/d3dx9.cpp";s=p.read_text()
    p.write_text(rep(s,"bind_constants(fx, pl.ps.vec(), pl.pconst, 32,","bind_constants(fx, pl.ps.vec(), pl.pconst, 224,"))
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="    call_method(dev,2);\n}\n\nstatic void ssss_bool_test(){"
    s=rep(s,a,'''    for(uint32_t reg:{32u,127u,223u}){
        CHECK(call_method(dev,109,{reg,v,1})==0);
        CHECK(call_method(dev,110,{reg,ret,1})==0);
        CHECK(!std::memcmp(gm_ptr(v),gm_ptr(ret),16));
    }
    CHECK(call_method(dev,109,{224,v,1})!=0);
    CHECK(call_method(dev,110,{224,ret,1})!=0);
    call_method(dev,2);
}

static void ssss_bool_test(){''')
    p.write_text(s)
    # Sample actual completed GPU pixels, without the touch overlay. 16 rows
    # every 120 presents, plus existing periodic draw/skip counters.
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="        ++presents_;\n        profile_frame();"
    s=rep(s,a,'''        ++presents_;
#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(presents_%120==1)ssss_frame_health();
#endif
        profile_frame();''')
    a="    void report() {\n        if (!recomp_env(\"D3D9_STATS\"))\n            return;"
    s=rep(s,a,r'''    void ssss_frame_health(){
        id<MTLTexture> kept;id<MTLCommandBuffer> cmd;
        {std::lock_guard<std::mutex> lock(kept_mutex_);kept=kept_;cmd=kept_cmd_;}
        if(!kept||!cmd||kept.pixelFormat!=MTLPixelFormatBGRA8Unorm){
            fprintf(stderr,"SSSS_GPU_FRAME_UNAVAILABLE frame=%llu\n",(unsigned long long)presents_);return;
        }
        [cmd waitUntilCompleted];
        if(cmd.status!=MTLCommandBufferStatusCompleted){
            fprintf(stderr,"SSSS_GPU_COMMAND_FAILED frame=%llu status=%ld %s\n",(unsigned long long)presents_,(long)cmd.status,cmd.error.localizedDescription.UTF8String);return;
        }
        uint32_t w=uint32_t(kept.width),h=uint32_t(kept.height);
        if(!w||!h||w>16384||h>16384)return;
        std::vector<uint8_t> row(size_t(w)*4);
        uint64_t lit=0,n=0,hash=1469598103934665603ull;
        {std::lock_guard<std::mutex> lock(kept_mutex_);
            for(unsigned i=0;i<16;++i){
                uint32_t y=uint32_t((uint64_t(h-1)*i)/15);
                [kept getBytes:row.data() bytesPerRow:w*4 fromRegion:MTLRegionMake2D(0,y,w,1) mipmapLevel:0];
                for(uint32_t x=0;x<w;++x){auto*q=&row[x*4];lit+=(q[0]|q[1]|q[2])>8;++n;for(int c=0;c<3;++c){hash^=q[c];hash*=1099511628211ull;}}
            }
        }
        fprintf(stderr,"SSSS_GPU_FRAME_HEALTH frame=%llu lit=%llu sampled=%llu hash=%016llx draws=%llu calls=%llu\n",
            (unsigned long long)presents_,(unsigned long long)lit,(unsigned long long)n,(unsigned long long)hash,(unsigned long long)draws_,(unsigned long long)stat_calls_);
    }
    void report() {
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if (!recomp_env("D3D9_STATS"))
            return;
#endif''')
    p.write_text(s)
    print("SSSS_RENDER_RECOVERY_READY PS3_FLOAT=224 managed_mips=checked frame_health=sampled",flush=True)
