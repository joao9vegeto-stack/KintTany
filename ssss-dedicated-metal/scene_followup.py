"""Correct false capability reporting and shadow sampler behavior.
Sample actual intermediate GPU passes only in the private CI probe."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Scene followup seam changed: "+a[:130])
    return s.replace(a,b,1)
def apply(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"void D9_CheckDeviceFormat(X86 *c) {\n    com_ret(c, D3D_OK9);\n}",'''void D9_CheckDeviceFormat(X86 *c) {
    // ATOC is a vendor FOURCC extension, not a supported texture format.
    // The original SSSS explicitly queries this feature at 004abd2c.
    if(arg(c,6)==0x434f5441u){
        fprintf(stderr,"SSSS_ATOC_NOT_SUPPORTED\\n");
        com_ret(c,0x8876086au);return;
    }
    com_ret(c, D3D_OK9);
}''')
    p.write_text(s)
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    s=rep(s,'return wgsl() ? "d9_shadow(tx" + n + ", sm" + n + ", " + c + ")"','return (wgsl() || lang == Lang::MSL) ? "d9_shadow(tx" + n + ", sm" + n + ", " + c + ")"')
    s=rep(s,"static float4 d9_shadow(depth2d<float> t, float4 c)","static float4 d9_shadow(depth2d<float> t, sampler sm, float4 c)")
    s=rep(s,"t.sample_compare(d9_shadow_sampler, c.xy, saturate(c.z), level(0))","t.sample_compare(sm, c.xy, saturate(c.z), level(0))")
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    s=rep(s,"id<MTLSamplerState> sampler(const uint32_t *st) {\n        uint64_t key = fnv(st, 14 * sizeof(uint32_t));","id<MTLSamplerState> sampler(const uint32_t *st,bool comparison=false) {\n        uint64_t key = fnv(st, 14 * sizeof(uint32_t));\n        if(comparison)key=mix(key,0x53535353434f4d50ull);")
    s=rep(s,"MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];\n        sd.sAddressMode","MTLSamplerDescriptor *sd = [MTLSamplerDescriptor new];\n        if(comparison)sd.compareFunction=MTLCompareFunctionLessEqual;\n        sd.sAddressMode")
    s=rep(s,"id<MTLSamplerState> smp = sampler(d.sampler_state + s * 14);","id<MTLSamplerState> smp = sampler(d.sampler_state + s * 14,depth&&!(variant.alpha_mask&(1u<<s)));")
    a="        bool want_color = flags & 1, want_depth = (flags & 2) && dz,\n             want_stencil = (flags & 4) && dz;"
    s=rep(s,a,a+'''
        // A load-action clear must not erase the unused part of a larger
        // shared depth attachment. Use the existing clipped clear draw.
        if((want_depth||want_stencil)&&c0&&dz&&
           (dz.width>std::max<NSUInteger>(c0.width>>target.color[0].level,1)||
            dz.height>std::max<NSUInteger>(c0.height>>target.color[0].level,1)))
            whole=false;''')
    a="    void end_pass() {\n        if (enc_) {\n            [enc_ endEncoding];\n            enc_ = nil;"
    s=rep(s,a,r'''    uint64_t ssss_snapshot_frame_=0;
    unsigned ssss_snapshot_count_=0;
    void ssss_snapshot_pass(){
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        // Title and boot use the same postprocess graph. Capture selected
        // early frames without requiring an already-black battle.
        if(!cmd_||!recomp_env("SSSS_FIRST_FRAME")||presents_%120!=1||
           (presents_>900&&ssss_black_run_<2))return;
        if(ssss_snapshot_frame_!=presents_){
            ssss_snapshot_frame_=presents_;ssss_snapshot_count_=0;
        }
        for(unsigned i=0;i<4&&ssss_snapshot_count_<32;++i){
            id<MTLTexture> t=pass_color_[i];
            if(!t||t.pixelFormat!=MTLPixelFormatBGRA8Unorm)continue;
            NSUInteger level=pass_target_.color[i].level,slice=pass_target_.color[i].face;
            NSUInteger w=std::max<NSUInteger>(t.width>>level,1),h=std::max<NSUInteger>(t.height>>level,1);
            if(w>4096||h>4096)continue;
            NSUInteger pitch=(w*4+255)&~NSUInteger(255);
            id<MTLBuffer> buf=[mtl_ newBufferWithLength:pitch*4 options:MTLResourceStorageModeShared];
            if(!buf)continue;
            id<MTLBlitCommandEncoder> blit=[cmd_ blitCommandEncoder];
            if(!blit)continue;
            for(unsigned row=0;row<4;++row){
                [blit copyFromTexture:t sourceSlice:slice sourceLevel:level
                    sourceOrigin:MTLOriginMake(0,(row+1)*h/5,0) sourceSize:MTLSizeMake(w,1,1)
                    toBuffer:buf destinationOffset:pitch*row destinationBytesPerRow:pitch
                    destinationBytesPerImage:pitch];
            }
            [blit endEncoding];
            const uint64_t frame=presents_;
            const unsigned seq=++ssss_snapshot_count_,rt=pass_target_.color[i].id;
            [cmd_ addCompletedHandler:^(id<MTLCommandBuffer> cb){
                if(cb.status!=MTLCommandBufferStatusCompleted)return;
                auto data=(const uint8_t*)buf.contents;
                uint64_t lit=0,alpha=0;
                for(unsigned row=0;row<4;++row)for(NSUInteger x=0;x<w;++x){
                    const uint8_t*q=data+row*pitch+x*4;
                    if((q[0]|q[1]|q[2])>8)++lit;
                    if(q[3])++alpha;
                }
                fprintf(stderr,"SSSS_PASS_PIXELS frame=%llu seq=%u rt=%u slot=%u size=%lux%lu lit=%llu alpha=%llu samples=%llu\n",
                    (unsigned long long)frame,seq,rt,i,(unsigned long)w,(unsigned long)h,
                    (unsigned long long)lit,(unsigned long long)alpha,(unsigned long long)(w*4));
            }];
        }
#endif
    }
    void end_pass() {
        if (enc_) {
            [enc_ endEncoding];
            enc_ = nil;
            ssss_snapshot_pass();''')
    p.write_text(s)
    print("SSSS_SCENE_FOLLOWUP_READY honest ATOC, per-stage shadow sampler, scoped depth clear and CI-only GPU pass samples",flush=True)
