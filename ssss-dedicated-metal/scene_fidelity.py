"""Preserve actual depth across differently sized D3D9 passes.
Do not fabricate textures, vertices, or depth values."""
def rep(s,a,b,count=1):
    if s.count(a)!=count:raise RuntimeError("Scene fidelity seam changed: "+a[:140])
    return s.replace(a,b)
def apply(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"        pl.viewport_set = false;\n        pl.scissor[0]","        pl.viewport_set = false;\n        pl.viewport_z[0]=0.0f;pl.viewport_z[1]=1.0f;\n        pl.scissor[0]")
    s=rep(s,"    d.depth_range[0] = pl.viewport_z[0];\n    d.depth_range[1] = pl.viewport_z[1];",
             "    d.depth_range[0] = pl.viewport_set?pl.viewport_z[0]:0.0f;\n    d.depth_range[1] = pl.viewport_set?pl.viewport_z[1]:1.0f;",2)
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a='''        // Metal requires every attachment to be the same size.
        if (pass_depth_ &&
            (pass_depth_.width !=
                 std::max<NSUInteger>(pass_color_[0].width >> t.color[0].level, 1) ||
             pass_depth_.height !=
                 std::max<NSUInteger>(pass_color_[0].height >> t.color[0].level, 1))) {
            id<MTLTexture> fit =
                depth_for_size(pass_depth_, pass_color_[0], t.color[0].level, pass_samples_);
            pass_depth_ = fit;
            rp.depthAttachment.texture = fit;
            rp.stencilAttachment.texture = fit;
        }'''
    s=rep(s,a,r'''        // Direct3D permits a larger depth surface. Explicit Metal
        // render dimensions constrain the pass without allocating a
        // disconnected depth texture, so subsequent passes see its writes.
        if(pass_depth_&&pass_color_[0]){
            const NSUInteger width=std::max<NSUInteger>(pass_color_[0].width>>t.color[0].level,1);
            const NSUInteger height=std::max<NSUInteger>(pass_color_[0].height>>t.color[0].level,1);
            if(pass_depth_.width!=width||pass_depth_.height!=height){
                if(pass_depth_.width<width||pass_depth_.height<height)return false;
                for(unsigned i=1;i<4;++i)if(pass_color_[i]&&
                    (std::max<NSUInteger>(pass_color_[i].width>>t.color[i].level,1)<width||
                     std::max<NSUInteger>(pass_color_[i].height>>t.color[i].level,1)<height))return false;
                rp.renderTargetWidth=width;rp.renderTargetHeight=height;
                static unsigned traces=0;
                if(traces++<32)fprintf(stderr,"SSSS_SHARED_DEPTH_PASS depth=%lux%lu area=%lux%lu id=%u\n",
                    (unsigned long)pass_depth_.width,(unsigned long)pass_depth_.height,
                    (unsigned long)width,(unsigned long)height,t.depth.id);
            }
        }''')
    # Avoid constructing and copying the float register bank if the same
    # register snapshot and shader remain bound on this encoder. Keep the
    # old byte-for-byte comparison for unknown serials and shader changes.
    a="        std::vector<float> vs_constants,ps_constants;"
    s=rep(s,a,a+"\n        uint64_t vs_serial=0,ps_serial=0,vs_code=0,ps_code=0;")
    s=rep(s,"set_constants(true, d.vconst, d.vconst_count, vp);","set_constants(true, d.vconst, d.vconst_count, vp,d.vconst_serial,vs_key);")
    s=rep(s,"set_constants(false, d.pconst, d.pconst_count, pp);","set_constants(false, d.pconst, d.pconst_count, pp,d.pconst_serial,ps_key);")
    s=rep(s,"    void set_constants(bool vertex, const float *c, uint32_t count, const d9sh::Program &p) {",
            """    void set_constants(bool vertex, const float *c, uint32_t count, const d9sh::Program &p,uint64_t serial,uint64_t code) {
        auto&last_serial=vertex?es_.vs_serial:es_.ps_serial;
        auto&last_code=vertex?es_.vs_code:es_.ps_code;
        if(serial&&serial==last_serial&&code==last_code)return;
        last_serial=serial;last_code=code;""")
    p.write_text(s)
    print("SSSS_SCENE_FIDELITY_READY shared depth, viewport range reset, exact constant serial fast path",flush=True)
