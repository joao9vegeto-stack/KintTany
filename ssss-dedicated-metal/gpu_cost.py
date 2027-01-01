"""What the phone was paying for and the game never asked for. Apply last.

Apple's GPUs draw in tiles: hidden surfaces cost nothing while no shader can discard a
pixel, and every render pass reads its targets into the tiles and writes them back.
One battle frame has about 65 passes, 28 of them at full size."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b,n=1):
    if s.count(a)!=n:raise RuntimeError(f"GPU cost seam changed ({s.count(a)}): "+a[:150])
    return s.replace(a,b)
def shaders(k):
    p=k/"dx/d3d9_msl.h";s=p.read_text()
    a="    uint64_t key() const {\n        return (uint64_t)alpha_mask << 48"
    s=rep(s,a,"""    // Tests the draw does not use. A shader that can discard a pixel turns off hidden
    // surface removal on Apple GPUs, whether or not it ever does.
    enum : uint8_t { NoAlphaTest = 1, NoClip = 2, NoFog = 4, Plain = 7 };
    uint8_t plain = 0;
    uint64_t key() const {
        return (uint64_t)plain << 8 | (uint64_t)alpha_mask << 48""")
    p.write_text(s)
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    a='''         "    float4 odepth = float4(vin.pos.z);\\n"
         "    if(any(vin.clip0 < float4(0.0)) || any(vin.clip1 < float2(0.0))) discard_fragment();\\n";
'''
    s=rep(s,a,'''         "    float4 odepth = float4(vin.pos.z);\\n";
    if (!(v.plain & PixelVariant::NoClip))
        s += "    if(any(vin.clip0 < float4(0.0)) || any(vin.clip1 < float2(0.0))) discard_fragment();\\n";
''')
    i=s.index("    float4 odepth = float4(vin.pos.z);")
    a='''    s += "    if (P.alpha_func != 8 &&\\n"
         "        !d9_cmp(P.alpha_func, floor(saturate(col.a) * 255.0 + 0.5), floor(P.alpha_ref * "
         "255.0 + 0.5)))\\n"
         "        discard_fragment();\\n"
         "    if (" +
'''
    s=rep(s,a,'''    if (!(v.plain & PixelVariant::NoAlphaTest))
        s += "    if (P.alpha_func != 8 &&\\n"
             "        !d9_cmp(P.alpha_func, floor(saturate(col.a) * 255.0 + 0.5), floor(P.alpha_ref * "
             "255.0 + 0.5)))\\n"
             "        discard_fragment();\\n";
    if (!(v.plain & PixelVariant::NoFog))
    s += "    if (" +
''')
    j=s.index("    if (!(v.plain & PixelVariant::NoFog))",i)
    a='''         "    }\\n"
         "    D9PSOut o;\\n"'''
    if s.count(a)!=1:raise RuntimeError("GPU cost seam changed: fog end")
    s=rep(s,a,'''         "    }\\n";
    s += "    D9PSOut o;\\n"''')
    p.write_text(s)
def metal(k):
    shutil.copyfile(H/"full-cover.h",k/"host/gpu/metal/ssss_full_cover.h")
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a='static std::atomic<double> g_game_gpu_ms{0}'
    s=rep(s,a,'#include "ssss_full_cover.h"\nextern "C" int host_heat(void);\n'+a)
    # ---- shader variants
    s=rep(s,"        v.projected_mask = uint16_t(key);\n","        v.projected_mask = uint16_t(key & 0xff);\n        v.plain = uint8_t(key >> 8 & 7);\n")
    s=rep(s,"            variant.projected_mask = uint16_t(d.projected_mask&feedback_mask);","            variant.projected_mask = uint16_t(d.projected_mask&feedback_mask&0xff);")
    a="        id<MTLFunction> vfn = function(vs_key, vp, variant, false);\n"
    s=rep(s,a,"""        variant.plain = (!may_fail_alpha(d.render_state) ? d9msl::PixelVariant::NoAlphaTest : 0) |
                        (!d.clip_mask ? d9msl::PixelVariant::NoClip : 0) |
                        (pp.major >= 3 || !d.render_state[28] ? d9msl::PixelVariant::NoFog : 0);
"""+a)
    a="        queue_function(key, program, {});\n"
    s=rep(s,a,"        d9msl::PixelVariant usual;\n        usual.plain = d9msl::PixelVariant::Plain;\n        queue_function(key, program, usual);\n")
    # What earlier versions noted about this game still says which shaders it uses.
    a="            for (const auto &hint : warm_hints_.shaders())\n"
    s=rep(s,a,"            for (auto hint : warm_hints_.shaders()) {\n                if (hint.pixel && !(hint.variant >> 8 & 7))\n                    hint.variant |= uint64_t(d9msl::PixelVariant::Plain) << 8;\n")
    a="                shader_hints_[{hint.code, hint.pixel}].push_back(hint);\n"
    s=rep(s,a,a+"            }\n")
    a="            for (const auto &hint : warm_hints_.pipelines()) {\n"
    s=rep(s,a,"            for (auto hint : warm_hints_.pipelines()) {\n                if (!(hint.variant >> 8 & 7))\n                    hint.variant |= uint64_t(d9msl::PixelVariant::Plain) << 8;\n")
    # ---- render passes
    a="        bool any = false;\n        pass_samples_ = 0;\n"
    s=rep(s,a,"        if (clear_stencil && (stencil & 0xff))\n            stencil_seen_ = true;\n"+a)
    a="        if(!d.render_state[7]&&!d.render_state[52])active_target.depth={};\n"
    s=rep(s,a,"        const bool needs_depth=d.render_state[7]||d.render_state[52];\n        if(!needs_depth)active_target.depth={};\n")
    a="""        if (!ensure_pass(active_target)) {
            skip("no render pass");
"""
    s=rep(s,a,"""        // Turning the depth test off does not need a pass of its own: the open pass goes on
        // with its depth buffer attached, unless this draw reads that buffer.
        auto reads=[&](uint32_t id){
            for(uint32_t stage=0;stage<16;++stage)
                if((feedback_mask>>stage&1)&&d.sampler_texture[stage]==id)return true;
            return false;
        };
        const bool same_colors=enc_&&!memcmp(pass_target_.color,active_target.color,sizeof active_target.color);
        if(!needs_depth){
            if(same_colors){
                if(pass_target_.depth.id&&!reads(pass_target_.depth.id))active_target.depth=pass_target_.depth;
            }else if(d.target.depth.id&&!reads(d.target.depth.id)&&expects_depth(d.target))
                active_target.depth=d.target.depth;
        }else if(same_colors&&!pass_target_.depth.id)
            expected_[pass_key_]=true; // one pass would have done: next frame it starts with depth
        if(d.render_state[52]&&!stencil_seen_){ // until now every stencil was zero
            stencil_seen_=true;
            end_pass();
        }
        const bool opened=!same_target(active_target);
        if(opened){
            end_pass();
            begin_pass(active_target,false,nullptr,false,0,false,0,
                       paints_all(d,vp,pp,active_target));
        }
        if(enc_&&needs_depth)pass_used_depth_=true;
        if (!enc_) {
            skip("no render pass");
""")
    a="""    bool begin_pass(const HostD9Target &t, bool clear_color, const float *rgba, bool clear_depth,
                    float z, bool clear_stencil, uint32_t stencil) {
"""
    s=rep(s,a,"""    static bool may_fail_alpha(const uint32_t *rs) {
        return rs[15] && rs[25] != 8 && !(rs[25] == 7 && !(rs[24] & 0xff));
    }
    // A pass is known by its target and how many passes that target has had this frame.
    uint64_t next_pass_key(const HostD9Target &t) {
        return mix(mix(t.color[0].id, t.color[1].id), turns_[t.color[0].id]);
    }
    bool expects_depth(const HostD9Target &t) {
        auto it = expected_.find(next_pass_key(t));
        return it != expected_.end() && it->second;
    }
    // The first draw of a pass covers every pixel and blends with none: what the target
    // held does not have to be read back.
    bool paints_all(const HostD9Draw &d, const d9sh::Program &vp, const d9sh::Program &pp,
                    const HostD9Target &t) {
        const uint32_t *rs = d.render_state;
        if (query_ || d.instance_count > 1 || rs[7] || rs[52] || rs[27] || may_fail_alpha(rs) ||
            d.clip_mask || rs[8] == 2 || d.primitive_count != 2 ||
            (d.primitive != 5 && d.primitive != 6) || t.color[0].level || !t.color[0].id)
            return false;
        for (const auto &in : pp.code)
            if (in.op == d9sh::OP_TEXKILL)
                return false;
        const uint32_t written = pp.major >= 2 ? d9msl::pixel_color_outputs(pp) | 1 : 1;
        const uint32_t masks[4] = {rs[168], rs[190], rs[191], rs[192]};
        Tex *first = tex_ptr(t.color[0].id);
        if (!first || first->cube)
            return false;
        for (int i = 0; i < 4; ++i) {
            if (!t.color[i].id)
                continue;
            Tex *c = tex_ptr(t.color[i].id);
            if (!c || !(written >> i & 1) || (masks[i] & 7) != 7 || t.color[i].level ||
                (!(masks[i] & 8) && c->desc.format != 22) || c->desc.width != first->desc.width ||
                c->desc.height != first->desc.height)
                return false;
        }
        const uint32_t w = first->desc.width, h = first->desc.height;
        if (rs[174] && (d.scissor[0] > 0 || d.scissor[1] > 0 || d.scissor[2] < (int32_t)w ||
                        d.scissor[3] < (int32_t)h))
            return false;
        auto span = [&](uint32_t id, const uint8_t *inline_data, size_t inline_size,
                        const uint8_t **data, size_t *size) {
            *data = inline_data;
            *size = inline_size;
            if (!id)
                return inline_data != nullptr;
            auto b = buffers_.find(id);
            if (b == buffers_.end())
                return false;
            *data = b->second.shadow.data();
            *size = b->second.shadow.size();
            return true;
        };
        float corner[4][4];
        for (uint32_t i = 0; i < 4; ++i) {
            int64_t at = (int64_t)d.start + i;
            if (d.index_buffer || d.inline_indices) {
                const uint8_t *data;
                size_t size;
                const uint32_t n = d.index_size == 4 ? 4 : 2;
                if (!span(d.index_buffer, d.inline_indices, d.inline_index_bytes, &data, &size))
                    return false;
                const size_t o = (size_t)((d.index_buffer ? d.start : 0) + i) * n;
                if (o + n > size)
                    return false;
                uint32_t v = 0;
                memcpy(&v, data + o, n);
                at = (int64_t)v + (d.index_buffer ? d.base_vertex : 0);
            }
            ssss_cover::Corner in;
            for (uint32_t e = 0; e + 8 <= d.decl_size; e += 8) {
                const uint8_t *q = d.decl + e;
                const uint32_t stream = q[0] | q[1] << 8, offset = q[2] | q[3] << 8, type = q[4];
                if (stream == 0xff)
                    break;
                if (stream >= 8 || q[5])
                    return false;
                for (const auto &v : vp.inputs) {
                    if (v.type != d9sh::R_INPUT || v.usage != q[6] || v.usage_index != q[7] || type > 3)
                        continue;
                    const HostD9Stream &st = d.stream[stream];
                    const uint8_t *data;
                    size_t size;
                    if (st.frequency & HOST_D9_STREAM_INSTANCE ||
                        !span(st.buffer, d.inline_vertices, d.inline_bytes, &data, &size))
                        return false;
                    const int64_t o = (int64_t)st.offset * (st.buffer ? 1 : 0) + at * st.stride + offset;
                    const uint32_t n = (type + 1) * 4;
                    if (o < 0 || (uint64_t)o + n > size)
                        return false;
                    auto &value = in.input[v.index & 15];
                    value = {{0, 0, 0, 1}, 15};
                    memcpy(value.v, data + o, n);
                }
            }
            if (!ssss_cover::position(vp, in, d.vconst, d.vconst_count, corner[i]))
                return false;
        }
        return ssss_cover::covers(corner, d.primitive == 5, rs[22], d.viewport, w, h, first->scale);
    }
    bool begin_pass(const HostD9Target &t, bool clear_color, const float *rgba, bool clear_depth,
                    float z, bool clear_stencil, uint32_t stencil, bool painted = false) {
        static const float black[4] = {0, 0, 0, 0};
        const bool game_clears = clear_color;
        if (painted && !clear_color) {
            clear_color = true; // no cheaper way to start a tile, and no stale memory in it
            rgba = black;
            ++loads_saved_;
        }
        (void)game_clears;
""")
    a="""                clear_stencil ? MTLLoadActionClear : MTLLoadActionLoad;
            rp.stencilAttachment.clearStencil = stencil & 0xff;
            rp.stencilAttachment.storeAction = MTLStoreActionStore;
"""
    s=rep(s,a,"""                clear_stencil || !stencil_seen_ ? MTLLoadActionClear : MTLLoadActionLoad;
            rp.stencilAttachment.clearStencil = clear_stencil ? stencil & 0xff : 0;
            // No draw of this game has tested the stencil yet: nothing to keep.
            rp.stencilAttachment.storeAction =
                stencil_seen_ ? MTLStoreActionStore : MTLStoreActionDontCare;
""")
    a="        ++passes_frame_;\n        enc_ = [cmd_ renderCommandEncoderWithDescriptor:rp];\n"
    s=rep(s,a,"""        ++passes_frame_;
        pass_key_ = next_pass_key(t);
        ++turns_[t.color[0].id];
        pass_used_depth_ = clear_depth;
        time_pass(rp, t);
        pass_draws_ = draws_;
        enc_ = [cmd_ renderCommandEncoderWithDescriptor:rp];
""")
    a="            [enc_ endEncoding];\n            enc_ = nil;\n            ssss_snapshot_pass();\n"
    s=rep(s,a,"""            [enc_ endEncoding];
            enc_ = nil;
            if (timed_ && timed_->open)
                timed_->rows.back().draws = uint32_t(draws_ - pass_draws_), timed_->open = false;
            if (pass_target_.depth.id && !pass_used_depth_) {
                auto it = expected_.find(pass_key_);
                if (it != expected_.end())
                    it->second = false;
            }
            ssss_snapshot_pass();
""")
    # A clear of colour alone does not need the depth buffer in the tiles.
    a="            end_pass();\n            begin_pass(target, want_color, rgba, want_depth, z, want_stencil, stencil);\n"
    s=rep(s,a,"""            end_pass();
            HostD9Target bare = target;
            if (!want_depth && !want_stencil && !expects_depth(target))
                bare.depth = {};
            begin_pass(bare, want_color, rgba, want_depth, z, want_stencil, stencil);
""")
    a="    void end_pass() {\n        if (enc_) {\n"
    s=rep(s,a,r'''    // Where a frame's GPU time goes, pass by pass: one frame in 900, from the GPU's own clock.
    struct Timed {
        struct Row {
            uint32_t id, w, h, draws;
            bool load, depth;
        };
        std::vector<Row> rows;
        id<MTLCounterSampleBuffer> samples;
        bool open = false;
    };
    static constexpr NSUInteger kTimedPasses = 120;
    std::shared_ptr<Timed> timed_;
    void time_frame() {
        timed_.reset();
        if (presents_ % 900 != 450)
            return;
        if (@available(macOS 11.0, iOS 14.0, *)) {
            if (![mtl_ supportsCounterSampling:MTLCounterSamplingPointAtStageBoundary])
                return;
            id<MTLCounterSet> clock = nil;
            for (id<MTLCounterSet> set in mtl_.counterSets)
                if ([set.name isEqualToString:MTLCommonCounterSetTimestamp])
                    clock = set;
            if (!clock)
                return;
            MTLCounterSampleBufferDescriptor *d = [MTLCounterSampleBufferDescriptor new];
            d.counterSet = clock;
            d.storageMode = MTLStorageModeShared;
            d.sampleCount = kTimedPasses * 4;
            NSError *error = nil;
            id<MTLCounterSampleBuffer> buffer = [mtl_ newCounterSampleBufferWithDescriptor:d error:&error];
            if (!buffer)
                return;
            timed_ = std::make_shared<Timed>();
            timed_->samples = buffer;
        }
    }
    void time_pass(MTLRenderPassDescriptor *rp, const HostD9Target &t) {
        if (!timed_ || timed_->rows.size() >= kTimedPasses)
            return;
        const NSUInteger at = timed_->rows.size() * 4;
        MTLRenderPassSampleBufferAttachmentDescriptor *a = rp.sampleBufferAttachments[0];
        a.sampleBuffer = timed_->samples;
        a.startOfVertexSampleIndex = at;
        a.endOfVertexSampleIndex = at + 1;
        a.startOfFragmentSampleIndex = at + 2;
        a.endOfFragmentSampleIndex = at + 3;
        timed_->rows.push_back({t.color[0].id, (uint32_t)pass_color_[0].width, (uint32_t)pass_color_[0].height, 0,
                                rp.colorAttachments[0].loadAction == MTLLoadActionLoad, pass_depth_ != nil});
        timed_->open = true;
    }
    void finish_timing() {
        if (!timed_ || !cmd_ || timed_->rows.empty())
            return;
        std::shared_ptr<Timed> t = timed_;
        timed_.reset();
        const uint64_t frame = presents_;
        [cmd_ addCompletedHandler:^(id<MTLCommandBuffer>) {
          NSData *data = [t->samples resolveCounterRange:NSMakeRange(0, t->rows.size() * 4)];
          if (data.length < t->rows.size() * 4 * sizeof(MTLCounterResultTimestamp))
              return;
          auto *v = (const MTLCounterResultTimestamp *)data.bytes;
          struct Cost {
              double ms;
              size_t row;
          };
          std::vector<Cost> cost;
          double vertex = 0, fragment = 0;
          auto span = [](uint64_t a, uint64_t b) { return b > a && b - a < 1000000000ull ? (b - a) / 1e6 : 0.0; };
          for (size_t i = 0; i < t->rows.size(); ++i) {
              const double f = span(v[i * 4 + 2].timestamp, v[i * 4 + 3].timestamp);
              vertex += span(v[i * 4].timestamp, v[i * 4 + 1].timestamp);
              fragment += f;
              cost.push_back({f, i});
          }
          std::sort(cost.begin(), cost.end(), [](const Cost &a, const Cost &b) { return a.ms > b.ms; });
          char line[1800];
          int at = snprintf(line, sizeof line, "SSSS_PASS_COST frame=%llu passes=%zu vertex_ms=%.2f fragment_ms=%.2f |",
                            (unsigned long long)frame, t->rows.size(), vertex, fragment);
          for (size_t i = 0; i < cost.size() && i < 24 && at < 1700; ++i) {
              const auto &r = t->rows[cost[i].row];
              at += snprintf(line + at, sizeof line - (size_t)at, " #%zu:%u:%ux%u%s%s:%u=%.2f", cost[i].row, r.id,
                             r.w, r.h, r.load ? "L" : "", r.depth ? "D" : "", r.draws, cost[i].ms);
          }
          fprintf(stderr, "%s\n", line);
        }];
    }
'''+a)
    # ---- targets in the GPU's own, compressed layout
    a="        td.storageMode = depth ? MTLStorageModePrivate : MTLStorageModeShared;\n"
    s=rep(s,a,"        const bool drawn_to = target && !t.info.block;\n        td.storageMode = depth || drawn_to ? MTLStorageModePrivate : MTLStorageModeShared;\n")
    a="        t.texture = [mtl_ newTextureWithDescriptor:td];\n        t.cube = td.textureType == MTLTextureTypeCube;\n"
    s=rep(s,a,"""        // A view that only changes sRGB or the order of the channels does not need the flag,
        // and with it the GPU leaves the texture uncompressed.
        if (drawn_to)
            td.usage &= ~MTLTextureUsagePixelFormatView;
"""+a)
    a="        if(t.depth&&t.texture){ssss_initialize_depth(t.texture);"
    s=rep(s,a,"        if(drawn_to&&!t.depth&&t.texture)initialize_color(t.texture);\n"+a)
    a="    void ssss_initialize_depth(id<MTLTexture> tex){\n"
    s=rep(s,a,"""    void initialize_color(id<MTLTexture> tex) {
        begin_frame();
        const NSUInteger faces = tex.textureType == MTLTextureTypeCube ? 6 : 1;
        for (NSUInteger face = 0; face < faces; ++face)
            for (NSUInteger level = 0; level < tex.mipmapLevelCount; ++level) {
                MTLRenderPassDescriptor *rp = [MTLRenderPassDescriptor renderPassDescriptor];
                rp.colorAttachments[0].texture = tex;
                rp.colorAttachments[0].level = level;
                rp.colorAttachments[0].slice = face;
                rp.colorAttachments[0].loadAction = MTLLoadActionClear;
                rp.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 0);
                rp.colorAttachments[0].storeAction = MTLStoreActionStore;
                [[cmd_ renderCommandEncoderWithDescriptor:rp] endEncoding];
            }
    }
    // The CPU's side of a target the CPU cannot see: through a buffer, in order with the draws.
    void put_level(Tex &t, uint32_t level, uint32_t face, NSUInteger w, NSUInteger h,
                   const uint8_t *data, uint32_t pitch) {
        if (t.texture.storageMode != MTLStorageModePrivate) {
            [t.texture replaceRegion:MTLRegionMake2D(0, 0, w, h)
                         mipmapLevel:level
                               slice:face
                           withBytes:data
                         bytesPerRow:pitch
                       bytesPerImage:0];
            return;
        }
        const NSUInteger row = w * (t.info.conv == Conv::Direct ? t.info.bytes : 4);
        id<MTLBuffer> b = [mtl_ newBufferWithLength:row * h options:MTLResourceStorageModeShared];
        if (!b)
            return;
        for (NSUInteger y = 0; y < h; ++y)
            memcpy((uint8_t *)b.contents + y * row, data + y * pitch, row);
        end_pass();
        begin_frame();
        id<MTLBlitCommandEncoder> blit = [cmd_ blitCommandEncoder];
        [blit copyFromBuffer:b
                   sourceOffset:0
              sourceBytesPerRow:row
            sourceBytesPerImage:row * h
                     sourceSize:MTLSizeMake(w, h, 1)
                      toTexture:t.texture
               destinationSlice:face
               destinationLevel:level
              destinationOrigin:MTLOriginMake(0, 0, 0)];
        [blit endEncoding];
        t.used = serial_;
    }
    bool get_level(Tex &t, uint32_t level, uint32_t face, NSUInteger w, NSUInteger h, uint32_t bpp,
                   uint8_t *out, uint32_t pitch) {
        if (t.texture.storageMode != MTLStorageModePrivate) {
            [t.texture getBytes:out
                    bytesPerRow:pitch
                  bytesPerImage:0
                     fromRegion:MTLRegionMake2D(0, 0, w, h)
                    mipmapLevel:level
                          slice:face];
            return true;
        }
        const NSUInteger row = w * bpp;
        id<MTLBuffer> b = [mtl_ newBufferWithLength:row * h options:MTLResourceStorageModeShared];
        if (!b)
            return false;
        end_pass();
        begin_frame();
        id<MTLBlitCommandEncoder> blit = [cmd_ blitCommandEncoder];
        [blit copyFromTexture:t.texture
                         sourceSlice:face
                         sourceLevel:level
                        sourceOrigin:MTLOriginMake(0, 0, 0)
                          sourceSize:MTLSizeMake(w, h, 1)
                            toBuffer:b
                   destinationOffset:0
              destinationBytesPerRow:row
            destinationBytesPerImage:row * h];
        [blit endEncoding];
        flush();
        wait();
        for (NSUInteger y = 0; y < h; ++y)
            memcpy(out + y * pitch, (const uint8_t *)b.contents + y * row, row);
        return true;
    }
"""+a)
    a="        settle(t.used); // draws already encoded read the old contents\n"
    s=rep(s,a,"        if (t.texture.storageMode != MTLStorageModePrivate)\n            settle(t.used); // draws already encoded read the old contents\n")
    a="""            [t.texture replaceRegion:MTLRegionMake2D(0, 0, pw, ph)
                         mipmapLevel:level
                               slice:face
                           withBytes:packed.data()
                         bytesPerRow:pw * bpp
                       bytesPerImage:0];
"""
    s=rep(s,a,"            put_level(t, level, face, pw, ph, packed.data(), pw * bpp);\n")
    a="""            [t.texture replaceRegion:region
                         mipmapLevel:level
                               slice:face
                           withBytes:scratch_.data()
                         bytesPerRow:w * 4
                       bytesPerImage:0];
"""
    s=rep(s,a,"            put_level(t, level, face, w, h, scratch_.data(), w * 4);\n")
    a="""        } else if (t.info.conv == Conv::Direct) {
            [t.texture replaceRegion:region
                         mipmapLevel:level
                               slice:face
                           withBytes:bytes
                         bytesPerRow:pitch
                       bytesPerImage:0];
"""
    s=rep(s,a,"        } else if (t.info.conv == Conv::Direct) {\n            put_level(t, level, face, w, h, bytes, pitch);\n")
    s=rep(s,"        if(t.texture.storageMode==MTLStorageModePrivate||d9gpu::is_dxt","        if(t.depth||d9gpu::is_dxt")
    a="""        settle(t.used);
        uint32_t pw = std::max<uint32_t>((uint32_t)t.texture.width >> level, 1);
"""
    s=rep(s,a,"        if (t.texture.storageMode != MTLStorageModePrivate)\n    "+a)
    a="""            [t.texture getBytes:bytes
                    bytesPerRow:pitch
                  bytesPerImage:0
                     fromRegion:MTLRegionMake2D(0, 0, pw, ph)
                    mipmapLevel:level
                          slice:face];
            return true;
"""
    s=rep(s,a,"            return get_level(t, level, face, pw, ph, bpp, bytes, pitch);\n")
    a="""        [t.texture getBytes:full.data()
                bytesPerRow:pw * bpp
              bytesPerImage:0
                 fromRegion:MTLRegionMake2D(0, 0, pw, ph)
                mipmapLevel:level
                      slice:face];
"""
    s=rep(s,a,"        if (!get_level(t, level, face, pw, ph, bpp, full.data(), pw * bpp))\n            return false;\n")
    a="""        [t.texture getBytes:bgra.data()
                bytesPerRow:w * 4
                 fromRegion:MTLRegionMake2D(0, 0, w, h)
                mipmapLevel:0];
"""
    s=rep(s,a,"        if (!get_level(t, 0, 0, w, h, 4, bgra.data(), w * 4))\n            return;\n")
    s=rep(s,"            td.usage=MTLTextureUsageShaderRead|MTLTextureUsagePixelFormatView;\n            t.feedback_texture","            td.usage=MTLTextureUsageShaderRead;\n            t.feedback_texture")
    # A second copy of every finished frame, only ever read by the build machine.
    a="        if (t.info.pixel != MTLPixelFormatBGRA8Unorm || !t.texture)\n            return;\n        std::lock_guard<std::mutex> lock(kept_mutex_);\n"
    s=rep(s,a,"""#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        static const bool kept = recomp_env("SSSS_DEVICE_GPU_AUDIT") != nullptr;
        if (!kept)
            return;
#endif
"""+a)
    # ---- resolution that follows the phone
    a="            t.scale = std::max(1.0f, s);\n            td.width = (NSUInteger)std::lround(td.width * t.scale);\n            td.height = (NSUInteger)std::lround(td.height * t.scale);\n"
    s=rep(s,a,"            t.scale = s;\n            td.width = std::max<NSUInteger>(1, (NSUInteger)std::lround(td.width * t.scale));\n            td.height = std::max<NSUInteger>(1, (NSUInteger)std::lround(td.height * t.scale));\n")
    a="    bool read_presented(uint8_t *rgb, uint32_t cap, uint32_t *w, uint32_t *h) override {\n"
    s=rep(s,a,r'''    // Fewer pixels when the phone cannot keep the game's speed or is getting hot, and the
    // chosen size again once it can. Between frames; the pictures of the old size carry over.
    void follow_phone() {
#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        static const bool off = recomp_env("SSSS_FIXED_SIZE") != nullptr;
#else
        static const bool off = recomp_env("SSSS_TRY_SIZES") == nullptr;
#endif
        static const float period = recomp_env("SSSS_GOAL") && atoi(recomp_env("SSSS_GOAL")) == 30 ? 1 / 30.f : 1 / 60.f;
        const double now = CACurrentMediaTime(), gap = now - follow_at_;
        follow_at_ = now;
        if (!step_)
            full_ = scale_;
        const float rows = base_rows_ * full_;
        if (off || rows < 640 || gap > .2)
            return;
        follow_gap_ += (gap - follow_gap_) * .03;
        const double gpu = g_game_gpu_ms.load() / 1e3;
        const int heat = host_heat();
        static const float steps[] = {1, .85f, .75f, .667f, .6f};
        const float low_rows = heat >= 3 ? 560.f : heat >= 2 ? 720.f : rows;
        int floor_ = 0; // no larger than this while hot
        while (floor_ < 4 && steps[floor_] * rows > low_rows + 8)
            ++floor_;
        int want = step_;
        const bool late = follow_gap_ > period * 1.07 && gpu > period * .8;
        slow_s_ = late ? slow_s_ + gap : std::max(0.0, slow_s_ - gap);
        const bool roomy = heat <= 1 && follow_gap_ < period * 1.03 && gpu < period * .6;
        easy_s_ = roomy ? easy_s_ + gap : 0;
        if (slow_s_ > 1.5 && step_ < 4 && steps[step_ + 1] * rows >= 532)
            want = step_ + 1;
        else if (easy_s_ > 20 && step_ > 0)
            want = step_ - 1;
        want = std::max(want, std::min(floor_, 4));
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        want = int(presents_ / std::max(1, atoi(recomp_env("SSSS_TRY_SIZES"))) % 5); // a test walks through every size
        step_at_ = 0;
#endif
        if (want == step_ || now - step_at_ < 2)
            return;
        step_ = want;
        step_at_ = now;
        slow_s_ = easy_s_ = 0;
        resize_targets(steps[want] * full_);
        fprintf(stderr, "SSSS_RESOLUTION rows=%.0f heat=%d gpu_ms=%.1f frame_ms=%.1f\n",
                steps[want] * rows, heat, gpu * 1e3, follow_gap_ * 1e3);
    }
    void resize_targets(float scale) {
        end_pass();
        flush();
        wait(); // the presenter may still be reading the last picture
        scale_ = scale;
        fitted_depth_.clear();
        std::vector<HostD9TextureDesc> again;
        for (auto &kv : textures_)
            if ((kv.second.desc.usage & (HOST_D9_USAGE_RENDERTARGET | HOST_D9_USAGE_DEPTH)) &&
                kv.second.desc.kind == HOST_D9_TEX_2D && kv.second.texture)
                again.push_back(kv.second.desc);
        constexpr uint32_t kOld = 0xfffffff0u;
        for (const HostD9TextureDesc &d : again) {
            id<MTLTexture> old = textures_[d.id].depth ? nil : textures_[d.id].texture;
            define(d);
            if (!old)
                continue;
            Tex &from = textures_[kOld];
            from = Tex{};
            from.desc = d;
            from.desc.id = kOld;
            from.texture = old;
            HostD9Surface a{}, b{};
            a.id = kOld;
            b.id = d.id;
            const int32_t all[4] = {0, 0, (int32_t)d.width, (int32_t)d.height};
            const MTLPixelFormat f = old.pixelFormat;
            const bool coarse = f == MTLPixelFormatR32Float || f == MTLPixelFormatRG32Float ||
                                f == MTLPixelFormatRGBA32Float; // not every GPU can smooth these
            stretch(a, all, b, all, coarse ? 1 : 2);
        }
        textures_.erase(kOld);
    }
    double follow_at_ = 0, follow_gap_ = 1 / 60.0, slow_s_ = 0, easy_s_ = 0, step_at_ = 0;
    int step_ = 0;
    float full_ = 1; // the scale the game was asked to run at
'''+a)
    a="        const float want = wanted_scale();\n        if (want <= 0 ||"
    s=rep(s,a,"        const float want = wanted_scale();\n        if (step_ || want <= 0 ||")
    a="        follow_drawable();\n"
    s=rep(s,a,"        follow_phone();\n"+a+"        turns_.clear();\n        time_frame();\n")
    a="        keep_presented(t, w, h);\n        flush();\n"
    s=rep(s,a,"        keep_presented(t, w, h);\n        finish_timing();\n        flush();\n")
    a="        uint32_t max_levels = 1;\n        for (uint32_t s = (uint32_t)std::max(td.width, td.height)"
    if s.count(a)!=1:raise RuntimeError("GPU cost seam changed: levels")
    a="    HostD9Target pass_target_{};\n"
    s=rep(s,a,a+"""    std::unordered_map<uint32_t, uint32_t> turns_;  // passes of each target this frame
    std::unordered_map<uint64_t, bool> expected_;   // passes that end up needing depth
    uint64_t pass_key_ = 0, pass_draws_ = 0, loads_saved_ = 0;
    bool pass_used_depth_ = false, stencil_seen_ = false;
""")
    s=rep(s,'        const bool conservative=recomp_env("SSSS_SAFE_STATE")!=nullptr;','        static const bool conservative=recomp_env("SSSS_SAFE_STATE")!=nullptr;')
    a='        fprintf(stderr,"SSSS_FEEDBACK frames=%llu copied=%llu avoided=%llu\\n",\n            (unsigned long long)frames,(unsigned long long)ssss_blits_,(unsigned long long)ssss_blits_saved_);'
    s=rep(s,a,'        fprintf(stderr,"SSSS_FEEDBACK frames=%llu copied=%llu avoided=%llu reloads_saved=%llu stencil=%d\\n",\n            (unsigned long long)frames,(unsigned long long)ssss_blits_,(unsigned long long)ssss_blits_saved_,(unsigned long long)loads_saved_,int(stencil_seen_));\n        loads_saved_=0;')
    s=rep(s,"        const bool game_clears = clear_color;\n","");s=rep(s,"        (void)game_clears;\n","")
    p.write_text(s)
def host(k):
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a='    const bool conservative = recomp_env("SSSS_SAFE_STATE") != nullptr;'
    p.write_text(rep(s,a,a.replace("const bool","static const bool")))
    # Where a crash really happened: the fault address, the thread's name and its calls.
    p=k/"platform/os_posix.cpp";s=p.read_text()
    a="#ifdef __APPLE__\n#include <mach-o/dyld.h>\n#endif"
    s=rep(s,a,"#ifdef __APPLE__\n#include <execinfo.h>\n#include <mach-o/dyld.h>\n#define OS_HAVE_BACKTRACE 1\n#endif")
    a="static void fault_trampoline(int sig) {\n"
    s=rep(s,a,r'''static void fault_hex(const char *label, unsigned long long v) {
    char b[80];
    size_t n = 0;
    while (label[n] && n < 48) {
        b[n] = label[n];
        ++n;
    }
    for (int i = 60; i >= 0; i -= 4)
        b[n++] = "0123456789abcdef"[v >> i & 15];
    ssize_t ignored = write(2, b, n);
    (void)ignored;
}
static void fault_trampoline(int sig, siginfo_t *info, void *) {
    static volatile sig_atomic_t entered = 0;
    if (entered++)
        _exit(7); // a second fault while this one is being written down
    fault_hex("\n[host] fault address=", (unsigned long long)(info ? info->si_addr : nullptr));
#ifdef __APPLE__
    fault_hex(" image=", (unsigned long long)_dyld_get_image_header(0));
    char name[64] = {};
    if (pthread_getname_np(pthread_self(), name, sizeof name) == 0 && name[0]) {
        size_t n = 0;
        while (n < sizeof name && name[n])
            ++n;
        ssize_t ignored = write(2, " thread=", 8);
        ignored = write(2, name, n);
        (void)ignored;
    }
#endif
''')
    a="""    signal(SIGSEGV, fault_trampoline);
    signal(SIGBUS, fault_trampoline);
    signal(SIGABRT, fault_trampoline);
"""
    s=rep(s,a,"""    struct sigaction action;
    memset(&action, 0, sizeof action);
    action.sa_sigaction = fault_trampoline;
    action.sa_flags = SA_SIGINFO;
    sigemptyset(&action.sa_mask);
    sigaction(SIGSEGV, &action, nullptr);
    sigaction(SIGBUS, &action, nullptr);
    sigaction(SIGABRT, &action, nullptr);
""")
    p.write_text(s)
    # exit() ran the destructors of threads' data while those threads were still drawing
    # and mixing sound: the fault after every normal end of the game.
    p=k/"host/sdl/platform_ui_ios.mm";s=p.read_text()
    a='    fprintf(stderr, "[ios] the game exited (%d); ending the app\\n", code);\n    fflush(stderr);\n    exit(code);\n'
    p.write_text(rep(s,a,a.replace("    fflush(stderr);\n    exit(code);\n","    fflush(nullptr);\n    _exit(code);\n")))
def kit(k):
    shaders(k);metal(k);host(k)
    print("SSSS_GPU_COST_READY hidden surfaces removed, passes joined, targets compressed, size follows heat",flush=True)
