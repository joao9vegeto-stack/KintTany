"""Avoid repeated equivalent GPU state uploads, retain actual depth/texture
behavior, and record generated shader source by real program key privately."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Metal efficiency seam: "+a[:130])
    return s.replace(a,b,1)
def apply(k):
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="        uint32_t feedback_mask=d9msl::pixel_sampler_mask(pp);"
    s=rep(s,a,r'''        if(pp.sampler_mask<0){
            uint32_t cubes=0;
            for(const auto&kv:pp.samplers)if(kv.first<16&&kv.second==d9sh::S_CUBE)cubes|=1u<<kv.first;
            pp.cube_samplers=cubes;pp.sampler_mask=d9msl::pixel_sampler_mask(pp);
        }
        const uint32_t feedback_mask=uint32_t(pp.sampler_mask);''')
    # Only shader-referenced stages affect its compiled variants.
    a="            if (t && t->texture && t->depth && t->desc.kind == HOST_D9_TEX_2D) {"
    s=rep(s,a,"            if ((feedback_mask>>s&1)&&t&&t->texture&&t->depth&&t->desc.kind==HOST_D9_TEX_2D) {")
    a="                if (bound[s] && bound[s]->desc.kind == HOST_D9_TEX_CUBE)"
    s=rep(s,a,"                if ((feedback_mask>>s&1)&&bound[s]&&bound[s]->desc.kind==HOST_D9_TEX_CUBE)")
    s=rep(s,"            variant.projected_mask = (uint16_t)d.projected_mask;","            variant.projected_mask = uint16_t(d.projected_mask&feedback_mask);")
    # Real constant arrays, including shader-local defs, compared byte for byte.
    # Cache scoped to a render encoder: every utility draw or new pass resets es_.
    a="        __unsafe_unretained id<MTLSamplerState> sampler[16] = {};"
    s=rep(s,a,a+"\n        std::vector<float> vs_constants,ps_constants;")
    a="        if (vertex)\n            [enc_ setVertexBytes:constants_.data()"
    s=rep(s,a,r'''        auto&previous=vertex?es_.vs_constants:es_.ps_constants;
        if(previous.size()==constants_.size()&&!memcmp(previous.data(),constants_.data(),constants_.size()*sizeof(float)))return;
        previous=constants_;
        if (vertex)
            [enc_ setVertexBytes:constants_.data()''')
    # Preserve exact program/variant provenance for analysis of black passes.
    s=rep(s,'snprintf(path, sizeof path, "%s/%016llx.msl", dir, (unsigned long long)key);',
        'snprintf(path,sizeof path,"%s/%s-%016llx-%016llx.msl",dir,pixel?"ps":"vs",(unsigned long long)code_key,(unsigned long long)(pixel?v.key():0));')
    p.write_text(s)
    print("SSSS_METAL_EFFICIENCY_READY cached sampler census and identical constants, private shader provenance",flush=True)
