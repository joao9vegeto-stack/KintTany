"""Build 21: observed x87 bounds checker and D3D9 texture/pixel fidelity."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Shader/depth contract seam changed: "+a[:120])
    return s.replace(a,b,1)
def aot_contract(root):
    p=root/"ssss-host/native_recovery.py";s=p.read_text()
    a='            try:statements=self.lf.translate(i,labels) if i.mnemonic not in terminal else ["RECOMP_TODO("]'
    s=rep(s,a,r'''            try:
                # CPU stores x87 registers as doubles. FXAM does not pop.
                # C3:C2:C0: NaN 001, normal 010, infinity 011, zero 100,
                # denormal 110; C1 is sign. These observed callers load
                # a real float before FXAM; no empty-stack approximation.
                if i.mnemonic=="fxam":
                    statements=["{ double v=*fst(c,0); uint32_t bits=signbit(v)?0x0200u:0u; switch(fpclassify(v)){case FP_NAN:bits|=0x0100u;break;case FP_INFINITE:bits|=0x0500u;break;case FP_ZERO:bits|=0x4000u;break;case FP_SUBNORMAL:bits|=0x4400u;break;default:bits|=0x0400u;break;} c->fpu_sw=(c->fpu_sw&~0x4700u)|bits; }"]
                elif i.mnemonic=="fstsw":
                    # Waiting and nonwaiting forms write the same status
                    # word in this existing masked-exception runtime.
                    statements=["SET16(c->eax, (uint16_t)c->fpu_sw);"] if i.op_str=="ax" else [self.lf.wr(i,i.operands[0],"(uint16_t)c->fpu_sw")]
                else:statements=self.lf.translate(i,labels) if i.mnemonic not in terminal else ["RECOMP_TODO("]''')
    a="        out.append(\"}\");body=\"\\n\".join(out)"
    s=rep(s,a,a+'''
        if entry in (0x00e79a00,0x00e79a30):
            if "AOT_UNSUPPORTED_INSTRUCTION" in body or "AOT_INVALID_FALLTHROUGH" in body:
                raise ValueError("Observed x87 bounds checker contains an unsupported instruction")
            print(f"SSSS_X87_BOUNDS_CHECK_LIFT_OK {entry:08x}",flush=True)''')
    compile(s,str(p),"exec");p.write_text(s)
def graphics_contract(k):
    # SM3 supports pixel constants addressed via aL. The old generator
    # silently used the static base register for these reads. The parser
    # already reads the relative token and expands the PS3 constant range.
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    s=rep(s,"if (s.rel && !p.pixel) {","if (s.rel && (!p.pixel || (lang == Lang::MSL && p.major >= 3 && s.rel_loop))) {")
    s=rep(s,"glsl() || wgsl() ? const_limit - 1 : 255);","glsl() || wgsl() ? const_limit - 1 : (p.pixel ? 223 : 255));")
    # Sample explicitly raw depth FOURCCs as depth values instead of PCF.
    # Reuse the Metal-only high variant field, unused for Metal alpha.
    a='''        if (is_depth(stage))
            return wgsl() ? "d9_shadow(tx" + n + ", sm" + n + ", " + c + ")"
                          : "d9_shadow(tx" + n + ", " + c + ")";'''
    s=rep(s,a,'''        if (is_depth(stage)) {
            if (lang == Lang::MSL && (variant.alpha_mask >> stage & 1))
                return "float4(tx" + n + ".sample(sm" + n + ", (" + c + ").xy).xxxx)";
            return wgsl() ? "d9_shadow(tx" + n + ", sm" + n + ", " + c + ")"
                          : "d9_shadow(tx" + n + ", " + c + ")";
        }''')
    # depth2d<float>::sample returns a scalar; use the scalar vector
    # constructor (replication), not a vector swizzle on a scalar.
    s=rep(s,'".sample(sm" + n + ", (" + c + ").xy).xxxx)"','".sample(sm" + n + ", (" + c + ").xy))"')
    p.write_text(s)
    p=k/"dx/d3d9.cpp";s=p.read_text()
    a="        it->cpu_dirty[slot] = 1;\n        it->any_dirty = true;"
    s=rep(s,a,a+'''
        // CPU lock/unlock is now the newest writer. A later lock must not
        // download the pre-update GPU image and overwrite these bytes.
        it->gpu_newer[slot] = 0;''')
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    # Don't attach a depth surface to a post-process pass when neither
    # depth nor stencil is enabled. In particular the log shows numerous
    # z=0/stencil=0 passes using depth textures as inputs.
    a="        if (!ensure_pass(d.target)) {"
    s=rep(s,a,'''        HostD9Target active_target=d.target;
        if(!d.render_state[7]&&!d.render_state[52])active_target.depth={};
        if (!ensure_pass(active_target)) {''')
    a='''            if (t && t->texture && t->depth && t->desc.kind == HOST_D9_TEX_2D)
                variant.depth_mask |= (uint16_t)(1u << s);'''
    s=rep(s,a,'''            if (t && t->texture && t->depth && t->desc.kind == HOST_D9_TEX_2D) {
                variant.depth_mask |= (uint16_t)(1u << s);
                if(t->desc.format==0x5a544e49u||t->desc.format==0x34324644u||t->desc.format==0x36314644u)
                    variant.alpha_mask |= (uint16_t)(1u << s);
            }''')
    # Sample XRGB render targets as alpha=1, even if an earlier pass
    # wrote an arbitrary alpha. Use views only for sampling, never attach
    # swizzled views to a framebuffer. Respect D3DSAMP_SRGBTEXTURE.
    a="    id<MTLTexture> texture = nil;\n    gpu::Texture imported;"
    s=rep(s,a,'''    id<MTLTexture> texture = nil;
    id<MTLTexture> linear_sample = nil, srgb_sample = nil;
    gpu::Texture imported;''')
    a="        if (t.info.block)\n            td.usage = MTLTextureUsageShaderRead;"
    s=rep(s,a,a+'''
        if(!depth&&(td.pixelFormat==MTLPixelFormatBGRA8Unorm||
           td.pixelFormat==MTLPixelFormatBC1_RGBA||td.pixelFormat==MTLPixelFormatBC2_RGBA||
           td.pixelFormat==MTLPixelFormatBC3_RGBA))td.usage|=MTLTextureUsagePixelFormatView;''')
    a="            if (tex)\n                t->used = serial_;\n            id<MTLTexture> use"
    s=rep(s,a,'''            if (tex){
                t->used=serial_;
                tex=ssss_sample_view(*t,d.sampler_state[s*14+11]!=0);
            }
            id<MTLTexture> use''')
    a="    id<MTLSamplerState> sampler(const uint32_t *st) {"
    s=rep(s,a,r'''    id<MTLTexture> ssss_sample_view(Tex&t,bool srgb){
        id<MTLTexture> tex=t.texture;
        MTLPixelFormat fmt=tex.pixelFormat;
        bool xrgb=t.desc.format==22;
        MTLPixelFormat sf=fmt;
        if(srgb)switch(fmt){
            case MTLPixelFormatBGRA8Unorm:sf=MTLPixelFormatBGRA8Unorm_sRGB;break;
            case MTLPixelFormatBC1_RGBA:sf=MTLPixelFormatBC1_RGBA_sRGB;break;
            case MTLPixelFormatBC2_RGBA:sf=MTLPixelFormatBC2_RGBA_sRGB;break;
            case MTLPixelFormatBC3_RGBA:sf=MTLPixelFormatBC3_RGBA_sRGB;break;
            default:break;
        }
        if(!xrgb&&sf==fmt)return tex;
        // ARC retains a local strong value; assign back explicitly, not through an unqualified reference.
        id<MTLTexture> view=srgb?t.srgb_sample:t.linear_sample;
        if(!view){
            MTLTextureSwizzleChannels sw=MTLTextureSwizzleChannelsMake(MTLTextureSwizzleRed,MTLTextureSwizzleGreen,MTLTextureSwizzleBlue,xrgb?MTLTextureSwizzleOne:MTLTextureSwizzleAlpha);
            view=[tex newTextureViewWithPixelFormat:sf textureType:tex.textureType
                   levels:NSMakeRange(0,tex.mipmapLevelCount) slices:NSMakeRange(0,t.cube?6:1) swizzle:sw];
            if(srgb)t.srgb_sample=view;
            else t.linear_sample=view;
            static unsigned traces=0;
            if(traces++<32)fprintf(stderr,"SSSS_SAMPLE_VIEW fmt=%08x srgb=%u xrgb=%u ok=%u\n",t.desc.format,unsigned(srgb),unsigned(xrgb),unsigned(view!=nil));
        }
        return view?view:tex;
    }
    id<MTLSamplerState> sampler(const uint32_t *st) {''')
    # Keep the actual source texture identity separate from the view;
    # log missing/mismatched resources rather than silently painting black.
    a="            id<MTLTexture> use = tex ? tex : depth ? placeholder_depth() : placeholder(cube);"
    s=rep(s,a,r'''            if(!tex&&d.sampler_texture[s]){
                uint64_t miss=mix(mix(ps_key,d.sampler_texture[s]),s);
                if(ssss_missing_samples_.size()<96&&ssss_missing_samples_.insert(miss).second)
                    fprintf(stderr,"SSSS_SAMPLE_UNAVAILABLE stage=%u id=%u ps=%016llx fmt=%08x depth=%u cube=%u rt=%u\n",
                        s,d.sampler_texture[s],(unsigned long long)ps_key,t?t->desc.format:0,unsigned(depth),unsigned(cube),d.target.color[0].id);
            }
'''+a)
    a="    unsigned ssss_black_run_=0,ssss_black_draws_=0;"
    s=rep(s,a,a+"\n    std::set<uint64_t> ssss_missing_samples_;")
    p.write_text(s)
    print("SSSS_SHADER_DEPTH_CONTRACT_READY: relative PS3 constants, sampled XRGB/sRGB, raw depth, CPU/GPU coherency",flush=True)
