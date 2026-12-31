"""Fix concrete D3D9 fidelity errors and trace sampled black frames."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Fidelity seam changed: "+a[:140])
    return s.replace(a,b,1)
def apply(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"D9_STUB(ColorFill, 4)","void Dev_ColorFill(X86*c);")
    s=rep(s,"D9_STUB(GetRenderTargetData, 3)","void Dev_GetRenderTargetData(X86*c);")
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    # D3DCLEAR_TARGET clears ALL attached color targets. For partial clears,
    # use one existing single-color shader pass per target; depth/stencil once.
    s=rep(s,"if (i == 0 && clear_color) {","if (clear_color) {")
    a="        if (!ensure_pass(target))\n            return;\n        // A partial clear"
    s=rep(s,a,'''        if(want_color&&(target.color[1].id||target.color[2].id||target.color[3].id)){
            HostD9Target first=target;
            for(int i=1;i<4;++i)first.color[i]={};
            clear(first,vp,count,rects,flags,color,z,stencil);
            for(int i=1;i<4;++i)if(target.color[i].id){
                HostD9Target extra{};extra.color[0]=target.color[i];
                clear(extra,vp,count,rects,1,color,z,stencil);
            }
            return;
        }
        if (!ensure_pass(target))
            return;
        // A partial clear''')
    # D3D9 samples undefined channels as one. Metal A8 is alpha-only and
    # samples zero RGB. Map RGB to one for shader reads, preserving A.
    a="        td.storageMode = depth ? MTLStorageModePrivate : MTLStorageModeShared;"
    s=rep(s,a,a+'''
        if(d.format==28&&!target){
            td.swizzle=MTLTextureSwizzleChannelsMake(MTLTextureSwizzleOne,MTLTextureSwizzleOne,MTLTextureSwizzleOne,MTLTextureSwizzleAlpha);
        }''')
    # Trace the actual black-frame render pass inputs. The normal menu uses
    # fewer than 10% lit pixels, so only activate after repeated wholly black
    # sampled frames well after boot. No synthetic colors or altered draws.
    a="    void draw(const HostD9Draw &d) override {\n        ++stat_calls_;"
    s=rep(s,a,a+r'''
#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(ssss_black_run_>=2&&ssss_black_draws_<48){
            uint64_t key=mix(mix(d.vs_key,d.ps_key),d.target.color[0].id);
            if(ssss_black_keys_.insert(key).second){
                ++ssss_black_draws_;
                for(const auto&rt:d.target.color)if(rt.id)ssss_black_targets_.insert(rt.id);
                for(uint32_t stage=0;stage<16;++stage)if(d.sampler_texture[stage])ssss_black_targets_.insert(d.sampler_texture[stage]);
                fprintf(stderr,"SSSS_BLACK_DRAW frame=%llu rt=%u,%u,%u,%u depth=%u vs=%016llx ps=%016llx z=%u zfunc=%u stencil=%u alphatest=%u blend=%u colorwrite=%x tex=%u,%u,%u,%u,%u,%u,%u,%u pconst=%u\n",
                    (unsigned long long)presents_,d.target.color[0].id,d.target.color[1].id,d.target.color[2].id,d.target.color[3].id,d.target.depth.id,
                    (unsigned long long)d.vs_key,(unsigned long long)d.ps_key,d.render_state[7],d.render_state[23],d.render_state[52],d.render_state[15],d.render_state[27],d.render_state[168],
                    d.sampler_texture[0],d.sampler_texture[1],d.sampler_texture[2],d.sampler_texture[3],d.sampler_texture[4],d.sampler_texture[5],d.sampler_texture[6],d.sampler_texture[7],d.pconst_count);
            }
        }
#endif''')
    a="    void ssss_frame_health(){"
    s=rep(s,a,'''    unsigned ssss_black_run_=0,ssss_black_draws_=0;
    std::set<uint64_t> ssss_black_keys_;
    std::set<uint32_t> ssss_black_targets_;
    void ssss_frame_health(){''')
    a='        fprintf(stderr,"SSSS_GPU_FRAME_HEALTH frame=%llu'
    s=rep(s,a,r'''        // The game's HUD stays colored over an entirely black 3D scene.
        // Inspect the central scene independently from the edges.
        uint64_t interior_lit=0,interior_samples=0;
        for(unsigned i=1;i<=5;++i){
            uint32_t y=uint32_t(uint64_t(h)*(i+1)/8);
            [kept getBytes:row.data() bytesPerRow:w*4 fromRegion:MTLRegionMake2D(0,y,w,1) mipmapLevel:0];
            for(uint32_t x=w/10;x<w-w/10;++x){auto*q=&row[x*4];interior_lit+=(q[0]|q[1]|q[2])>16;++interior_samples;}
        }
        fprintf(stderr,"SSSS_SCENE_HEALTH frame=%llu center_lit=%llu center_samples=%llu\n",
            (unsigned long long)presents_,(unsigned long long)interior_lit,(unsigned long long)interior_samples);
        if(presents_>900&&(lit==0||(interior_samples&&interior_lit*100<interior_samples*3)))++ssss_black_run_;
        else {ssss_black_run_=0;ssss_black_draws_=0;ssss_black_keys_.clear();ssss_black_targets_.clear();}
        // Sample intermediate BGRA render targets only after the submitted
        // command buffer completed. Bound the work to 8 targets, 4 rows.
        if(ssss_black_run_==2||ssss_black_run_==3||ssss_black_run_==8){
            unsigned count=0;
            for(auto&entry:textures_){
                auto&t=entry.second;
                if(count>=32)break;
                if(!ssss_black_targets_.empty()&&!ssss_black_targets_.count(entry.first))continue;
                if(!t.texture||t.depth||t.cube||!(t.desc.usage&HOST_D9_USAGE_RENDERTARGET)||
                   t.texture.pixelFormat!=MTLPixelFormatBGRA8Unorm||
                   t.texture.storageMode!=MTLStorageModeShared||!t.used||t.used>serial_)continue;
                const uint32_t tw=uint32_t(t.texture.width),th=uint32_t(t.texture.height);
                if(!tw||!th||tw>16384||th>16384)continue;
                std::vector<uint8_t> row2(size_t(tw)*4);uint64_t nz=0,total=0;
                for(unsigned i=0;i<4;++i){
                    [t.texture getBytes:row2.data() bytesPerRow:tw*4 fromRegion:MTLRegionMake2D(0,(uint64_t(th-1)*i)/3,tw,1) mipmapLevel:0];
                    for(uint32_t x=0;x<tw;++x){auto*q=&row2[x*4];nz+=(q[0]|q[1]|q[2])>8;++total;}
                }
                fprintf(stderr,"SSSS_BLACK_INTERMEDIATE id=%u size=%ux%u format=%08x lit=%llu sampled=%llu\n",entry.first,tw,th,t.desc.format,(unsigned long long)nz,(unsigned long long)total);
                ++count;
            }
        }
        fprintf(stderr,"SSSS_GPU_FRAME_HEALTH frame=%llu''')
    # Use the existing standard header if present, otherwise add it.
    if "#include <set>" not in s:
        s=rep(s,"#include <map>","#include <map>\n#include <set>")
    p.write_text(s)
    print("SSSS_FIDELITY_CONTRACT_READY: MRT clears, real ColorFill/readback, A8 sampling, bounded pass audit",flush=True)
