"""DXVK 2.3.1 / Direct3D9 reference corrections, no game binary changes.
Sources: DXVK d3d9_format.cpp, dxso_compiler.cpp, d3d9_device.cpp;
Microsoft texld, D3DDECLTYPE, D3DLOCKED_RECT and SM3 declarations.
Private actual source images permit texture-vs-coordinate comparison.
"""
from pathlib import Path
def rep(s,a,b,n=1):
    if s.count(a)!=n:raise RuntimeError("DX9 reference seam changed: "+a[:140])
    return s.replace(a,b)
def apply(k):
    p=k/"dx/d3d9_shader.h";s=p.read_text()
    s=rep(s,"    uint32_t usage = 0, usage_index = 0, type = 0, index = 0;",
          "    uint32_t usage = 0, usage_index = 0, type = 0, index = 0;\n    uint32_t mask = 15; // DCL component mask; keep legacy aggregate initializers")
    p.write_text(s)
    p=k/"dx/d3d9_shader.cpp";s=p.read_text()
    s=rep(s,"DclIn{decl & 0x1f, (decl >> 16) & 0xf, d.type, d.index}",
          "DclIn{decl & 0x1f, (decl >> 16) & 0xf, d.type, d.index, d.mask?d.mask:15u}",2)
    p.write_text(s)
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    # DXVK applies the sampler result swizzle after sampling and before
    # the destination mask. Preserve the normal SM2 identity path.
    s=rep(s,"                write(in.dst, sample(in.src[1].index, S(0), in.ctrl == 1, in.ctrl == 2));",
          '                write(in.dst, "("+sample(in.src[1].index,S(0),in.ctrl==1,in.ctrl==2)+")"+swizzle(in.src[1].swz));')
    a="    std::string sm3_input(uint32_t index) {"
    s=rep(s,a,r'''    static bool split_semantic(const std::vector<DclIn>&decl,uint32_t index){
        unsigned n=0;
        for(const auto&d:decl)if(d.index==index)++n;
        return n>1;
    }
    static std::string semantic_slot(const DclIn&d,bool output){
        if(d.usage==5&&d.usage_index<10)
            return std::string(output?"ot[":"t[")+std::to_string(d.usage_index)+"]";
        if(d.usage==10&&d.usage_index<2)
            return std::string(output?"od[":"iv[")+std::to_string(d.usage_index)+"]";
        if(d.usage==11&&d.usage_index==0)return output?"ofog":"float4(vin.fog)";
        if(output&&(d.usage==0||d.usage==9))return "opos";
        if(output&&d.usage==4)return "opsize";
        return "";
    }
    static bool valid_split(const std::vector<DclIn>&decl,bool output,std::string*why){
        for(const auto&d:decl)if(split_semantic(decl,d.index)){
            unsigned used=0;
            for(const auto&e:decl)if(e.index==d.index){
                if(e.index>= (output?12u:10u)||!e.mask||(used&e.mask)||semantic_slot(e,output).empty()){
                    if(why)*why="invalid packed SM3 declaration";return false;
                }
                used|=e.mask;
            }
        }
        return true;
    }
    static std::string packed_setup(const std::vector<DclIn>&decl,bool output){
        std::string result;
        for(const auto&d:decl)if(split_semantic(decl,d.index)){
            std::string reg=std::string(output?"ov[":"pv[")+std::to_string(d.index)+"]";
            std::string semantic=semantic_slot(d,output);
            std::string mask=".";
            for(unsigned i=0;i<4;++i)if(d.mask&(1u<<i))mask+="xyzw"[i];
            if(mask==".xyzw")mask="";
            result+="    "+(output?semantic:reg)+mask+" = "+(output?reg:semantic)+mask+";\n";
        }
        return result;
    }
'''+a+'''
        if(lang==Lang::MSL&&split_semantic(p.inputs,index))return "pv["+std::to_string(index)+"]";''')
    s=rep(s,"    std::string sm3_output(uint32_t index) {","    std::string sm3_output(uint32_t index) {\n        if(lang==Lang::MSL&&split_semantic(p.outputs,index))return \"ov[\"+std::to_string(index)+\"]\";")
    start=s.index("bool vertex_source(");end=s.index("bool pixel_source(",start)
    chunk=s[start:end]
    chunk=rep(chunk,"    Gen g(p, Lang::MSL);","    if(p.major>=3&&!Gen::valid_split(p.outputs,true,why))return false;\n    Gen g(p, Lang::MSL);")
    chunk=rep(chunk,"    s += g.body;",'''    if(p.major>=3)s+="    float4 ov[12] = {};\\n";
    s += g.body;
    if(p.major>=3)s+=Gen::packed_setup(p.outputs,true);''')
    s=s[:start]+chunk+s[end:]
    start=s.index("bool pixel_source(");end=s.index("uint32_t pixel_sampler_mask(",start)
    chunk=s[start:end]
    chunk=rep(chunk,"    Gen g(p, Lang::MSL);","    if(p.major>=3&&!Gen::valid_split(p.inputs,false,why))return false;\n    Gen g(p, Lang::MSL);")
    chunk=rep(chunk,"    s += g.body;",'''    if(p.major>=3){
        s+="    float4 pv[10] = {};\\n";
        s+=Gen::packed_setup(p.inputs,false);
    }
    s += g.body;''')
    s=s[:start]+chunk+s[end:]
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    # D3D9 R/RG sample defaults from DXVK d3d9_format.cpp.
    # Keep these swizzles on views, never the render-target attachments.
    s=rep(s,"        bool xrgb=t.desc.format==22||t.desc.format==33;",
          """        bool xrgb=t.desc.format==22||t.desc.format==33;
        bool single=t.desc.format==111||t.desc.format==114;
        bool dual=t.desc.format==34||t.desc.format==112||t.desc.format==115;
        bool luminance=t.desc.format==81;""")
    s=rep(s,"        if(!xrgb&&sf==fmt)return tex;","        if(!xrgb&&!single&&!dual&&!luminance&&sf==fmt)return tex;")
    s=rep(s,"MTLTextureSwizzleChannelsMake(MTLTextureSwizzleRed,MTLTextureSwizzleGreen,MTLTextureSwizzleBlue,xrgb?MTLTextureSwizzleOne:MTLTextureSwizzleAlpha)",
          "MTLTextureSwizzleChannelsMake(MTLTextureSwizzleRed,luminance?MTLTextureSwizzleRed:single?MTLTextureSwizzleOne:MTLTextureSwizzleGreen,luminance?MTLTextureSwizzleRed:(single||dual)?MTLTextureSwizzleOne:MTLTextureSwizzleBlue,(xrgb||single||dual||luminance)?MTLTextureSwizzleOne:MTLTextureSwizzleAlpha)")
    a="        t.texture = [mtl_ newTextureWithDescriptor:td];"
    s=rep(s,a,'''        if(!depth&&(d.format==111||d.format==114||d.format==34||d.format==112||d.format==115||d.format==81))
            td.usage|=MTLTextureUsagePixelFormatView;
'''+a)
    s=rep(s,"#if TARGET_OS_OSX\n        bc_ = true;\n#endif","// Respect the actual device BC capability on every Apple platform.")
    s=rep(s,"MtlFormat format_info(uint32_t fmt, bool bc) {",'''MtlFormat format_info(uint32_t fmt, bool bc) {
    if(fmt==81){MtlFormat m;m.pixel=MTLPixelFormatR16Unorm;m.conv=Conv::Direct;m.bytes=2;return m;}''')
    # Real fallback for devices lacking native BC: never treat compressed
    # blocks as four bytes per texel. Reuse existing tested DXT decoder.
    s=rep(s,"    MtlFormat m;\n    m.conv = f.conv;",
          """    MtlFormat m;
    if(!bc&&d9gpu::is_dxt(fmt)){
        m.pixel=MTLPixelFormatBGRA8Unorm;m.conv=Conv::Direct;m.bytes=4;m.block=false;
        return m;
    }
    m.conv = f.conv;""")
    a="        MTLRegion region = MTLRegionMake2D(0, 0, w, h);"
    s=rep(s,a,r'''        // Keep an original-source preview, keyed to the resource ID
        // in SSSS_TEXTURE_BIND. CI only, bounded and private.
        ssss_source_preview(t,face,level,bytes,pitch,w,h);
        std::vector<uint8_t> unpacked;
        if(d9gpu::is_dxt(t.desc.format)&&!t.info.block){
            if(!ssss_decode_bc(bytes,w,h,pitch,t.desc.format,unpacked))return;
            bytes=unpacked.data();pitch=w*4;
        }
'''+a)
    a="    bool read(uint32_t id, uint32_t face, uint32_t level, uint8_t *bytes, uint32_t pitch) override {"
    s=rep(s,a,r'''    // Handle padded block rows and partial final blocks. The source
    // is the game's own texture payload, not an invented fallback.
    static bool ssss_decode_bc(const uint8_t*bytes,uint32_t w,uint32_t h,uint32_t pitch,uint32_t fmt,std::vector<uint8_t>&out){
        if(!bytes||!w||!h||w>16384||h>16384)return false;
        uint32_t row=((w+3)/4)*(fmt==d9gpu::FMT_DXT1?8u:16u),rows=(h+3)/4;
        if(pitch<row)return false;
        if(pitch==row){d9gpu::decode_dxt(bytes,w,h,fmt,out);return true;}
        std::vector<uint8_t> packed(size_t(row)*rows);
        for(uint32_t y=0;y<rows;++y)memcpy(packed.data()+size_t(y)*row,bytes+size_t(y)*pitch,row);
        d9gpu::decode_dxt(packed.data(),w,h,fmt,out);return true;
    }
    void ssss_source_preview(const Tex&t,uint32_t face,uint32_t level,const uint8_t*bytes,uint32_t pitch,uint32_t w,uint32_t h){
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        const char*dir=recomp_env("SSSS_VISUAL_DIR");
        // Reserve a separate budget for selection/battle resources. Early
        // scene textures must not exhaust the budget before HUD atlases load.
        const bool late=presents_>=2200;
        static uint64_t preview_budgets[2]={};
        uint64_t&preview_pixels=preview_budgets[late?1:0];
        if(preview_pixels+uint64_t(w)*h>150000000)return;
        if(!dir||!*dir||level||face||!bytes||t.depth||
           !w||!h||w>4096||h>4096||ssss_source_previews_.size()>=1200||
           ssss_source_previews_.count(t.desc.id))return;
        // Only authored sampled textures, not render targets.
        if(t.desc.usage&(HOST_D9_USAGE_RENDERTARGET|HOST_D9_USAGE_DEPTH))return;
        std::vector<uint8_t> converted;
        const uint8_t*src=bytes;uint32_t stride=pitch;
        if(d9gpu::is_dxt(t.desc.format)){
            if(!ssss_decode_bc(bytes,w,h,pitch,t.desc.format,converted))return;
            src=converted.data();stride=w*4;
        }else if(t.desc.format==21||t.desc.format==22){
            if(pitch<w*4)return;
        }else return;
        // Atlas cells cannot be identified in the old 192-pixel previews.
        const uint32_t limit=(late&&w>=512&&h>=128)?1024u:192u;
        uint32_t tw=std::min(limit,w),th=std::max(1u,uint32_t(uint64_t(h)*tw/w));
        if(th>limit){tw=std::max(1u,uint32_t(uint64_t(tw)*limit/th));th=limit;}
        std::vector<uint8_t> rgb(size_t(tw)*th*3);
        for(uint32_t y=0;y<th;++y)for(uint32_t x=0;x<tw;++x){
            const uint8_t*q=src+size_t(uint64_t(y)*h/th)*stride+uint64_t(x)*w/tw*4;
            auto*d=&rgb[(size_t(y)*tw+x)*3];d[0]=q[2];d[1]=q[1];d[2]=q[0];
        }
        char path[4096];int n=snprintf(path,sizeof path,"%s/texture-%u-%ux%u.ppm",dir,t.desc.id,w,h);
        if(n>0&&size_t(n)<sizeof path)if(FILE*f=fopen(path,"wb")){
            bool ok=fprintf(f,"P6\n%u %u\n255\n",tw,th)>0;
            ok=fwrite(rgb.data(),1,rgb.size(),f)==rgb.size()&&ok;ok=fclose(f)==0&&ok;
            if(ok){ssss_source_previews_.insert(t.desc.id);preview_pixels+=uint64_t(w)*h;}else std::remove(path);
        }
#endif
    }
'''+a)
    s=rep(s,"    std::set<uint64_t> ssss_binding_keys_;","    std::set<uint64_t> ssss_binding_keys_;\n    std::set<uint32_t> ssss_source_previews_;")
    # Decompressed BC textures do not have a reversible guest readback.
    s=rep(s,"if(t.texture.storageMode==MTLStorageModePrivate||t.info.block||",
          "if(t.texture.storageMode==MTLStorageModePrivate||d9gpu::is_dxt(t.desc.format)||t.info.block||")
    p.write_text(s)
    # Capture actual original shader bytes with the same key as MSL dumps.
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a="void host_d9_shader_created(const uint8_t *bytes, uint32_t size, uint64_t key, int pixel) {"
    # Signature is stable; if wrapping changes, fail in portable prepare.
    s=rep(s,a,a+r'''
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    if(const char*dir=recomp_env("SSSS_VISUAL_DIR");dir&&*dir&&bytes&&size&&size<=65536){
        static unsigned saved=0;
        if(saved<2048){
            char path[4096];int n=snprintf(path,sizeof path,"%s/shaders/%s-%016llx.dx9",dir,pixel?"ps":"vs",(unsigned long long)key);
            if(n>0&&size_t(n)<sizeof path)if(FILE*f=fopen(path,"wb")){
                bool ok=fwrite(bytes,1,size,f)==size;ok=fclose(f)==0&&ok;
                if(ok)++saved;else std::remove(path);
            }
        }
    }
#endif
''')
    p.write_text(s)
    print("SSSS_DX9_REFERENCE_READY packed DCL, result swizzle, R/RG defaults, BC fallback, private texture previews and original shader tokens",flush=True)
