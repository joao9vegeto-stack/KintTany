"""Texture identity, exact state snapshots and actual geometry accounting.
Original game resources only. Differential run is diagnostic, not a gate bypass."""
def rep(s,a,b,count=1):
    if s.count(a)!=count:raise RuntimeError("Texture binding seam changed: "+a[:150])
    return s.replace(a,b)
def apply(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    a="static void target_viewport(ComObj *dev, const HostD9Target &t, int32_t vp[4]) {"
    s=rep(s,a,r'''// Every MRT has its own write mask. Stencil is a distinct writer.
static void ssss_mark_draw_writes(ComObj*dev,const D9Pipeline&pl){
    static constexpr unsigned masks[4]={168,190,191,192};
    for(unsigned i=0;i<4;++i){
        if(!(pl.rs[masks[i]]&15u))continue;
        ComObj*s=com_get(pl.color_target[i]);
        if(!i&&!s)s=com_get(dev->render_target);
        gpu_drawn_into(s);
    }
    const bool stencil_write=pl.rs[52]&&(pl.rs[59]&255u)&&
        (pl.rs[53]!=1||pl.rs[54]!=1||pl.rs[55]!=1||
         (pl.rs[185]&&(pl.rs[186]!=1||pl.rs[187]!=1||pl.rs[188]!=1)));
    if((pl.rs[7]&&pl.rs[14])||stencil_write)gpu_drawn_into(com_get(dev->zbuffer_obj));
}
'''+a)
    s=rep(s,"""    bool color_write = !pl.rs_set[168] || (pl.rs[168] & 0xf) != 0;
    bool z_write = (!pl.rs_set[14] || pl.rs[14]) && (!pl.rs_set[7] || pl.rs[7]);
    gpu_target_drawn(dev, color_write, z_write);""","    ssss_mark_draw_writes(dev,pl);",2)
    p.write_text(s)
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    s=rep(s,"            if (serial && serial == last.serial) {",
          "            if (serial && serial == last.serial && memcmp(b.bytes.data()+last.at,regs,bytes)==0) {")
    s=rep(s,"            const bool compare = !serial || recomp_ab::old(recomp_ab::CONSTCMP);",
          "            const bool compare = true; // compare actual register contents even if serial is stale")
    s=rep(s,"    const bool bank = !recomp_ab::old(recomp_ab::CONSTBANK);",
          "    const bool conservative = recomp_env(\"SSSS_SAFE_STATE\") != nullptr;\n    const bool bank = !conservative && !recomp_ab::old(recomp_ab::CONSTBANK);")
    s=rep(s,"    if (!draw->state_version || draw->state_version != b.state_version) {",'''    const bool exact_state=b.state_version&&b.state_at+16*14*4+256*4+256<=b.bytes.size()&&
        !memcmp(b.bytes.data()+b.state_at,draw->sampler_state?draw->sampler_state:zero_samplers,16*14*4)&&
        !memcmp(b.bytes.data()+b.state_at+16*14*4,draw->render_state?draw->render_state:zero_states,256*4)&&
        !memcmp(b.bytes.data()+b.state_at+16*14*4+256*4,draw->render_state_set?draw->render_state_set:zero_set,256);
    if (conservative || !draw->state_version || draw->state_version != b.state_version || !exact_state) {''')
    a="    Command c{Op::TextureUpload};"
    s=rep(s,a,r'''    // Bounded private CI evidence: the exact payload supplied by the game
    // to the host queue. Full hashes, no image extraction on iPhone.
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    static const bool audit=recomp_env("SSSS_FIRST_FRAME")!=nullptr;
    static unsigned uploads=0;
    if(audit&&uploads<24000){
        ++uploads;
        uint64_t hash=14695981039346656037ull;
        for(uint32_t i=0;i<size;++i){hash^=bytes[i];hash*=1099511628211ull;}
        fprintf(stderr,"SSSS_TEXTURE_SOURCE id=%u face=%u mip=%u pitch=%u bytes=%u fnv=%016llx\n",
                id,face,level,pitch,size,(unsigned long long)hash);
    }
#endif
'''+a)
    p.write_text(s)
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    # D3D9 TEXLDL applies the sampler's result swizzle before destination
    # mask (Microsoft TEXLDL specification). No change for identity swizzle.
    s=rep(s,"            write(in.dst, sample(in.src[1].index, S(0), false, false, true));",
          '            write(in.dst, "("+sample(in.src[1].index, S(0), false, false, true)+")"+swizzle(in.src[1].swz));')
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    s=rep(s,"""        memcpy((uint8_t *)b.contents + transient_used_ - size, bytes, size);
        [enc_ setVertexBuffer:b offset:transient_used_ - size atIndex:slot];""",
          """        const NSUInteger off=transient_used_-((size+15u)&~15u);
        memcpy((uint8_t *)b.contents+off,bytes,size);
        [enc_ setVertexBuffer:b offset:off atIndex:slot];""")
    # A feedback copy is a resource, not a sampler view: two stages may
    # sample the same resource with different sRGB settings.
    s=rep(s,"        id<MTLTexture> feedback[16]={};","        id<MTLTexture> feedback[16]={},feedback_raw[16]={};")
    s=rep(s,"""            for(uint32_t old=0;old<stage;++old)
                if(d.sampler_texture[old]==texture_id&&feedback[old]){feedback[stage]=feedback[old];break;}
            if(!feedback[stage])if(Tex*t=tex_ptr(texture_id)){
                id<MTLTexture> snap=ssss_feedback_copy(*t);
                if(snap){
                    Tex sampled{};sampled.desc=t->desc;sampled.texture=snap;
                    feedback[stage]=ssss_sample_view(sampled,d.sampler_state[stage*14+11]!=0);
                }
            }""","""            for(uint32_t old=0;old<stage;++old)
                if(d.sampler_texture[old]==texture_id&&feedback_raw[old]){feedback_raw[stage]=feedback_raw[old];break;}
            if(Tex*t=tex_ptr(texture_id)){
                if(!feedback_raw[stage])feedback_raw[stage]=ssss_feedback_copy(*t);
                if(feedback_raw[stage]){
                    Tex sampled{};sampled.desc=t->desc;sampled.texture=feedback_raw[stage];
                    feedback[stage]=ssss_sample_view(sampled,d.sampler_state[stage*14+11]!=0);
                }
            }""")
    # Retain the bytewise fast path, not an unverifiable serial shortcut.
    s=rep(s,"        if(serial&&serial==last_serial&&code==last_code)return;",
          "        const bool conservative=recomp_env(\"SSSS_SAFE_STATE\")!=nullptr;\n        // Serial alone cannot establish the current register contents.")
    s=rep(s,"        if(previous.size()==constants_.size()&&!memcmp(previous.data(),constants_.data(),constants_.size()*sizeof(float)))return;",
          "        if(!conservative&&previous.size()==constants_.size()&&!memcmp(previous.data(),constants_.data(),constants_.size()*sizeof(float)))return;")
    a="            id<MTLTexture> use = tex ? tex : depth ? placeholder_depth() : placeholder(cube);"
    s=rep(s,a,a+r'''
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
            if(recomp_env("SSSS_FIRST_FRAME")&&presents_>=900&&presents_%120==1){
                if(ssss_binding_frame_!=presents_){ssss_binding_frame_=presents_;ssss_binding_keys_.clear();}
                uint64_t binding_key=mix(mix(mix(ps_key,d.target.color[0].id),s),d.sampler_texture[s]);
                if(ssss_binding_keys_.size()<256&&ssss_binding_keys_.insert(binding_key).second){
                    fprintf(stderr,"SSSS_TEXTURE_BIND frame=%llu rt=%u vs=%016llx ps=%016llx stage=%u id=%u fmt=%08x size=%ux%u actual=%u srgb=%u depth=%u cube=%u\n",
                      (unsigned long long)presents_,d.target.color[0].id,(unsigned long long)vs_key,
                      (unsigned long long)ps_key,s,d.sampler_texture[s],t?t->desc.format:0,
                      t?t->desc.width:0,t?t->desc.height:0,unsigned(tex!=nil),d.sampler_state[s*14+11],
                      unsigned(depth),unsigned(cube));
                }
            }
#endif''')
    s=rep(s,"    std::set<uint64_t> ssss_black_keys_;",
          "    std::set<uint64_t> ssss_black_keys_;\n    uint64_t ssss_binding_frame_=0;\n    std::set<uint64_t> ssss_binding_keys_;")
    # A counter is not proof that a draw reached Metal. Preserve normal
    # drawing semantics while explicitly checking missing/invalid indices.
    start=s.index("    void encode_primitives(const HostD9Draw &d) {")
    end=s.index("\n    void dump(Tex &t,",start)
    chunk=s[start:end]
    chunk=rep(chunk,"    void encode_primitives","    bool encode_primitives")
    chunk=rep(chunk,"        uint32_t count = d.primitive_count;",
          "        if(!d.primitive_count||d.primitive_count>0x15555555u){skip(\"invalid primitive count\");return false;}\n        uint32_t count = d.primitive_count;")
    chunk=rep(chunk,"        default:\n            return;\n        }\n        if (!d.primitive_count)\n            return;",
          "        default:\n            skip(\"invalid primitive type\");return false;\n        }")
    chunk=rep(chunk,"                   instanceCount:instances];\n            return;","                   instanceCount:instances];\n            return true;")
    a="        if (!fan) {\n            if (d.index_buffer) {"
    chunk=rep(chunk,a,'''        if(indexed){
            const uint64_t count_needed=fan?uint64_t(count)+2:count;
            if(d.index_buffer){
                auto b=buffers_.find(d.index_buffer);
                if(b==buffers_.end()||!b->second.buffer||
                   (uint64_t(d.start)+count_needed)*isize>b->second.buffer.length){
                    skip("missing or invalid index buffer");return false;
                }
            }else if(count_needed*isize>d.inline_index_bytes){
                skip("invalid inline indices");return false;
            }
        }
'''+a)
    chunk=rep(chunk,"                if (b == buffers_.end() || !b->second.buffer)\n                    return;",
          "                if (b == buffers_.end() || !b->second.buffer){skip(\"missing index buffer\");return false;}")
    chunk=rep(chunk,"                if ((uint64_t)(d.start + count) * isize > b->second.buffer.length)\n                    return;",
          "                if ((uint64_t(d.start)+count)*isize>b->second.buffer.length){skip(\"invalid index buffer span\");return false;}")
    chunk=rep(chunk,"            return;\n        }\n        // A fan","            return true;\n        }\n        // A fan")
    chunk=rep(chunk,"                      instanceCount:instances];\n    }",
          "                      instanceCount:instances];\n        return true;\n    }")
    if "return;" in chunk:raise RuntimeError("Unclassified primitive return")
    s=s[:start]+chunk+s[end:]
    s=rep(s,"        encode_primitives(d);\n        ++draws_;","        if(!encode_primitives(d))return;\n        ++draws_;")
    p.write_text(s)
    print("SSSS_TEXTURE_BINDING_VALIDATION_READY exact state and constants, MRT ownership, TEXLDL result swizzle, per-stage feedback, actual draw accounting",flush=True)
def probe(root):
    p=root/"ssss-aot-closure/metal-retry.py";s=p.read_text()
    a='            raise SystemExit("Metal probe failed for a non-recoverable reason: "+(fatal or "no qualifying live nonblack frames"))'
    s=rep(s,a,'''            # One controlled diagnostic of the same native archive. It
            # cannot publish a build under a different renderer configuration.
            if not fatal and data.get("battle_native_returned") is True and data.get("battle_visible_distinct_frames",0)<3:
                import os
                baseline_json=result.read_bytes();baseline_log=log.read_bytes()
                print("SSSS_TEXTURE_DIFFERENTIAL_BEGIN same archive; no state cache, synchronous draw queue",flush=True)
                try:
                    result.unlink(missing_ok=True);log.unlink(missing_ok=True)
                    alt=subprocess.run([sys.executable,"-u",str(ROOT/"ssss-first-frame/probe.py")],
                        env=dict(os.environ,RECOMP_SSSS_SAFE_STATE="1",RECOMP_D3D9_THREAD="0"),check=False)
                    if result.exists():shutil.copyfile(result,O/"first-frame-differential.json")
                    if log.exists():shutil.copyfile(log,O/"first-frame-differential.log")
                    print("SSSS_TEXTURE_DIFFERENTIAL_RESULT",alt.returncode,flush=True)
                finally:
                    result.write_bytes(baseline_json);log.write_bytes(baseline_log)
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
