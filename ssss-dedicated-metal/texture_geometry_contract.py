"""Texture storage/LockRect, float targets and SM3 interpolation fidelity.
Keep real game data. No synthetic fallback images or forced shader results."""
def rep(s,a,b,count=1):
    if s.count(a)!=count:raise RuntimeError("Texture geometry seam changed: "+a[:140])
    return s.replace(a,b)
def apply(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    # G32R32F is eight bytes, not the default four. All resource geometry
    # and row pitches must agree with the Metal texture.
    s=rep(s,"    case 113: // A16B16G16R16, A16B16G16R16F","    case 115: // G32R32F\n    case 113: // A16B16G16R16, A16B16G16R16F")
    a="void Surf_LockRect(X86 *c) {"
    s=rep(s,a,r'''// D3D9 returns pBits at the requested rectangle's origin, with
// the full surface pitch. Returning the base address for every rectangle
// corrupts atlases and partially updated character/menu images.
static bool ssss_lock_span(ComObj*s,uint32_t rect,uint32_t&lo,uint32_t&hi){
    if(!s||s->kind!=K_D3D9SURFACE||s->blob.empty()||s->blob.size()>0xffffffffu)return false;
    int64_t l=0,t=0,r=s->width,b=s->height;
    if(rect){
        if(!gm_valid(rect,16))return false;
        l=int32_t(rd32(rect));t=int32_t(rd32(rect+4));r=int32_t(rd32(rect+8));b=int32_t(rd32(rect+12));
    }
    if(l<0||t<0||r<=l||b<=t||r>s->width||b>s->height)return false;
    uint64_t unit=format_bytes(s->rmask),cols=r-l,rows=b-t;
    if(uint32_t block=dxt_block_bytes(s->rmask)){
        if(((l|t)&3)||((r&3)&&r!=s->width)||((b&3)&&b!=s->height))return false;
        unit=block;cols=(cols+3)/4;rows=(rows+3)/4;l/=4;t/=4;
    }
    uint64_t first=uint64_t(t)*s->pitch+uint64_t(l)*unit;
    uint64_t last=first+(rows-1)*s->pitch+cols*unit;
    if(!unit||!cols||!rows||uint64_t(l)*unit+cols*unit>s->pitch||last>s->blob.size())return false;
    lo=uint32_t(first);hi=uint32_t(last);return true;
}
static void ssss_surface_lock(X86*c,ComObj*s,uint32_t out,uint32_t rect,uint32_t flags){
    if(!out||!gm_valid(out,8)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);wr32(out+4,0);
    uint32_t lo=0,hi=0;
    if(!s||s->lock_count||s->samples>1||!ssss_lock_span(s,rect,lo,hi)||
       ((flags&0x2000u)&&((flags&0x10u)||rect))){com_ret(c,D3DERR_INVALIDCALL);return;}
    uint32_t staged=stage_lock(s,lo,hi);
    if(!staged){com_ret(c,E_OUTOFMEMORY);return;}
    // Read-only locks must not mark the GPU mirror CPU-newer.
    if(flags&0x10u)s->lock_hi=s->lock_lo;
    wr32(out,s->pitch);wr32(out+4,staged+lo);
    static unsigned reports=0;
    if(rect&&reports++<32)fprintf(stderr,"SSSS_RECT_LOCK id=%u fmt=%08x offset=%u pitch=%u flags=%x\n",s->id,s->rmask,lo,s->pitch,flags);
    com_ret(c,D3D_OK9);
}
static void ssss_surface_unlock(X86*c,ComObj*s){
    if(!s||!s->lock_count){com_ret(c,D3DERR_INVALIDCALL);return;}
    stage_unlock(s);com_ret(c,D3D_OK9);
}
void Surf_LockRect(X86 *c) {''')
    old='''    if (!s || !out) {
        com_ret(c, D3DERR_INVALIDCALL);
        return;
    }
    uint32_t staged = stage_lock(s);
    wr32(out, s->pitch);
    wr32(out + 4, staged);
    com_ret(c, staged ? D3D_OK9 : E_OUTOFMEMORY);'''
    for fn,rect,flags in (("Surf_LockRect",2,3),("Tex_LockRect",3,4),("Tex_LockRectCube",4,5)):
        start=s.index("void "+fn+"(X86 *c) {");end=s.index("\n}",start)+2
        body=s[start:end];body=rep(body,old,f"    ssss_surface_lock(c,s,out,arg(c,{rect}),arg(c,{flags}));")
        s=s[:start]+body+s[end:]
    s=rep(s,"    stage_unlock(com_this_arg(c));\n    com_ret(c, D3D_OK9);\n}\n// D3DSURFACE_DESC","    ssss_surface_unlock(c,com_this_arg(c));\n}\n// D3DSURFACE_DESC")
    s=rep(s,"    stage_unlock(texture_level(com_this_arg(c), arg(c, 1)));\n    com_ret(c, D3D_OK9);","    ssss_surface_unlock(c,texture_level(com_this_arg(c),arg(c,1)));")
    s=rep(s,"    stage_unlock(cube_face(com_this_arg(c), arg(c, 1), arg(c, 2)));\n    com_ret(c, D3D_OK9);","    ssss_surface_unlock(c,cube_face(com_this_arg(c),arg(c,1),arg(c,2)));")
    s=rep(s,"        if (persistent) {\n            // Only the bytes the open locks covered","        if (persistent || o->kind==K_D3D9SURFACE) {\n            // Only the bytes the open locks covered")
    # Populate every D3DSURFACE_DESC field, not only dimensions and format.
    a='''    if (!s || !d) {
        com_ret(c, D3DERR_INVALIDCALL);
        return;
    }
    memset(gm_ptr(d), 0, 32);
    wr32(d + 0, s->rmask ? s->rmask : 22);
    wr32(d + 24, s->width);
    wr32(d + 28, s->height);
    com_ret(c, D3D_OK9);'''
    s=rep(s,a,'''    if (!s || !d || !gm_valid(d,32)) {com_ret(c,D3DERR_INVALIDCALL);return;}
    memset(gm_ptr(d),0,32);
    wr32(d,s->rmask?s->rmask:22);wr32(d+4,1);wr32(d+8,s->d3d_usage);
    wr32(d+12,s->d3d_pool);wr32(d+16,s->samples>1?s->samples:0);
    wr32(d+24,s->width);wr32(d+28,s->height);com_ret(c,D3D_OK9);''')
    a='''    set_eax(c, (tex && !tex->caps && !tex->surfaces.empty()) ? (uint32_t)tex->surfaces.size() : 1);'''
    s=rep(s,a,'''    set_eax(c,tex?(tex->caps?tex->pal_flags:uint32_t(tex->surfaces.size())):0);''')
    a='''    ComObj *s = texture_level(tex, arg(c, 1));
    uint32_t d = arg(c, 2);
    if (!tex || !d) {
        com_ret(c, D3DERR_INVALIDCALL);
        return;
    }
    memset(gm_ptr(d), 0, 32);
    wr32(d + 0, tex->rmask ? tex->rmask : 22);
    wr32(d + 24, s ? s->width : tex->width);
    wr32(d + 28, s ? s->height : tex->height);
    com_ret(c, D3D_OK9);'''
    s=rep(s,a,'''    uint32_t level=arg(c,1),d=arg(c,2);
    if(!tex||!d||!gm_valid(d,32)||level>=(tex->caps?tex->pal_flags:tex->surfaces.size())){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    memset(gm_ptr(d),0,32);
    wr32(d,tex->rmask?tex->rmask:22);wr32(d+4,1);wr32(d+8,tex->d3d_usage);wr32(d+12,tex->d3d_pool);
    wr32(d+24,std::max(1u,tex->width>>level));wr32(d+28,std::max(1u,tex->height>>level));
    com_ret(c,D3D_OK9);''')
    # Do not discard GPU ownership on a failed readback. This also handles
    # native RG32F/RGBA16F targets instead of only 32-bit packed color.
    a='''    it->gpu_newer[slot] = 0;
    if (s->bpp == 32 && !s->blob.empty()) {
        HostD9Surface r = surface_ref(s);
        host_d9_texture_read(id, r.face, r.level, s->blob.data(), s->pitch);
    }'''
    s=rep(s,a,'''    if(!s->blob.empty()){
        HostD9Surface r=surface_ref(s);
        if(host_d9_texture_read(id,r.face,r.level,s->blob.data(),s->pitch))it->gpu_newer[slot]=0;
    }''')
    s=rep(s,"RES_STUB(Tex, GenerateMipSubLevels)",r'''void Tex_GenerateMipSubLevels(X86*c){
    auto*t=com_this_arg(c);
    if(t&&(t->d3d_usage&0x400u)&&ssss_mip_chain(t,true)){
        static unsigned reports=0;if(reports++<16)fprintf(stderr,"SSSS_AUTOGEN_MIPS_OK id=%u levels=%zu\n",t->id,t->surfaces.size());
        return;
    }
    static unsigned unsupported=0;if(unsupported++<16)fprintf(stderr,"SSSS_AUTOGEN_MIPS_UNSUPPORTED id=%u\n",t?t->id:0);
}''')
    # Forward declaration because the validated chain implementation is
    # later in the translation unit than the resource method table.
    s=rep(s,"void Tex_GenerateMipSubLevels(X86*c){","static bool ssss_mip_chain(ComObj*,bool);\nvoid Tex_GenerateMipSubLevels(X86*c){")
    p.write_text(s)
    # Test the actual COM methods and byte offsets, not a synthetic image.
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="    if(rt)call_method(rt,2);if(rb)call_method(rb,2);"
    s=rep(s,a,a+r'''
    {
        uint32_t area=heap_alloc(64,false,16);
        CHECK(area!=0);
        CHECK(call_method(dev,23,{8,8,3,0,21,2,out,0})==0);uint32_t t=rd32(out);
        if(area&&t){
            // Texture slots: GetLevelDesc=17, LockRect=19, UnlockRect=20.
            CHECK(call_method(t,17,{1,area})==0);
            CHECK(rd32(area)==21&&rd32(area+4)==1&&rd32(area+12)==2&&rd32(area+24)==4&&rd32(area+28)==4);
            CHECK(call_method(t,17,{3,area})!=0);
            wr32(area,2);wr32(area+4,3);wr32(area+8,4);wr32(area+12,5);
            CHECK(call_method(t,19,{0,area+16,area,0})==0);
            uint32_t ptr=rd32(area+20),pitch=rd32(area+16);
            CHECK(ptr&&pitch==32);
            if(ptr){wr32(ptr,0xff112233u);wr32(ptr+pitch+4,0xff445566u);}
            CHECK(call_method(t,20,{0})==0);
            auto*o=com_this(t);auto*sf=o?com_get(o->surfaces[0]):nullptr;CHECK(sf);
            if(sf){uint32_t x=0,y=0,z=0;memcpy(&x,sf->blob.data()+104,4);memcpy(&y,sf->blob.data()+140,4);memcpy(&z,sf->blob.data(),4);
                CHECK(x==0xff112233u&&y==0xff445566u&&z==0);}
            CHECK(call_method(t,19,{0,area+16,area,0x10})==0);
            ptr=rd32(area+20);if(ptr)wr32(ptr,0);
            CHECK(call_method(t,20,{0})==0);
            CHECK(call_method(t,19,{0,area+16,area,0x10})==0);
            ptr=rd32(area+20);CHECK(ptr&&rd32(ptr)==0xff112233u);
            CHECK(call_method(t,20,{0})==0);
            wr32(area+8,9);CHECK(call_method(t,19,{0,area+16,area,0})!=0);
        }
        if(t)call_method(t,2);
        CHECK(call_method(dev,23,{8,8,1,0,0x31545844u,2,out,0})==0);t=rd32(out);
        if(area&&t){
            wr32(area,4);wr32(area+4,4);wr32(area+8,8);wr32(area+12,8);
            CHECK(call_method(t,19,{0,area+16,area,0})==0);
            uint32_t ptr=rd32(area+20);CHECK(ptr&&rd32(area+16)==16);
            if(ptr)wr32(ptr,0x12345678u);
            CHECK(call_method(t,20,{0})==0);
            auto*o=com_this(t);auto*sf=o?com_get(o->surfaces[0]):nullptr;CHECK(sf);
            if(sf){uint32_t x=0;memcpy(&x,sf->blob.data()+24,4);CHECK(x==0x12345678u);}
            wr32(area,1);CHECK(call_method(t,19,{0,area+16,area,0})!=0);
        }
        if(t)call_method(t,2);
        if(area)heap_free(area);
    }
''')
    p.write_text(s)
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    # SM3 TEXCOORD8/9 must not alias TEXCOORD0/1. Extend only MSL.
    for array in ("t","ot"):
        a=f'                    snprintf(buf, sizeof buf, "{array}[%u]", d.usage_index & 7);'
        s=rep(s,a,f'''                    if(d.usage_index>=(lang==Lang::MSL?10u:8u)){{fail("unsupported TEXCOORD semantic index");return { 'F4 + "(0.0)"' if array=="t" else '"junk"'};}}
                    snprintf(buf,sizeof buf,"{array}[%u]",d.usage_index);''')
    s=rep(s,"    float4 t4; float4 t5; float4 t6; float4 t7;","    float4 t4; float4 t5; float4 t6; float4 t7;\n    float4 t8; float4 t9;")
    s=rep(s,r'"    float4 ot[8] = {};\n"',r'"    float4 ot[10] = {};\n"')
    # Only the Metal emitter, not the separate WGSL emitter.
    a=r'"    o.t4 = ot[4]; o.t5 = ot[5]; o.t6 = ot[6]; o.t7 = ot[7];\n"'
    start=s.index("bool vertex_source(");end=s.index("bool pixel_source(",start)
    chunk=s[start:end];chunk=rep(chunk,a,a+'\n         '+r'"    o.t8=ot[8]; o.t9=ot[9];\n"')
    s=s[:start]+chunk+s[end:]
    for name in ("tc","t"):
        a=r'"    float4 '+name+r'[8] = { vin.t0, vin.t1, vin.t2, vin.t3, vin.t4, vin.t5, vin.t6, vin.t7 };\n"'
        b=a.replace("[8]","[10]").replace("vin.t7 }","vin.t7, vin.t8, vin.t9 }")
        s=rep(s,a,b)
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="MtlFormat format_info(uint32_t fmt, bool bc) {"
    s=rep(s,a,a+'''
    if(fmt==34||fmt==112||fmt==115){
        MtlFormat m;
        m.pixel=fmt==34?MTLPixelFormatRG16Unorm:fmt==112?MTLPixelFormatRG16Float:MTLPixelFormatRG32Float;
        m.conv=Conv::Direct;m.bytes=fmt==115?8:4;return m;
    }
    if(fmt==32||fmt==33){MtlFormat m;m.pixel=MTLPixelFormatRGBA8Unorm;m.conv=Conv::Direct;m.bytes=4;return m;}
''')
    s=rep(s,"bool xrgb=t.desc.format==22;","bool xrgb=t.desc.format==22||t.desc.format==33;")
    s=rep(s,"case MTLPixelFormatBGRA8Unorm:sf=MTLPixelFormatBGRA8Unorm_sRGB;break;","case MTLPixelFormatBGRA8Unorm:sf=MTLPixelFormatBGRA8Unorm_sRGB;break;\n            case MTLPixelFormatRGBA8Unorm:sf=MTLPixelFormatRGBA8Unorm_sRGB;break;")
    s=rep(s,"if(!depth&&(td.pixelFormat==MTLPixelFormatBGRA8Unorm||","if(!depth&&(td.pixelFormat==MTLPixelFormatRGBA8Unorm||td.pixelFormat==MTLPixelFormatBGRA8Unorm||")
    # Readback previously assumed four bytes per pixel even for float targets.
    a="        if (t.texture.storageMode == MTLStorageModePrivate || t.info.block)\n            return false;"
    s=rep(s,a,'''        if(t.texture.storageMode==MTLStorageModePrivate||t.info.block||
           (t.info.conv!=Conv::Direct&&t.info.conv!=Conv::ForceAlpha)||
           level>=t.texture.mipmapLevelCount||face>=(t.cube?6u:1u))return false;
        const uint32_t bpp=t.info.bytes;
        if(!bpp||uint64_t(std::max(1u,t.desc.width>>level))*bpp>pitch)return false;''')
    start=s.index("    bool read(uint32_t id,");end=s.index("    // ---- buffers",start)
    chunk=s[start:end]
    for a,b in [("pw * ph * 4","pw * ph * bpp"),("bytesPerRow:pw * 4","bytesPerRow:pw * bpp"),("(size_t)x * 4, &full[((size_t)sy * pw + sx) * 4],\n                       4);","(size_t)x * bpp, &full[((size_t)sy * pw + sx) * bpp],\n                       bpp);")]:
        chunk=rep(chunk,a,b)
    s=s[:start]+chunk+s[end:]
    p.write_text(s)
    print("SSSS_TEXTURE_GEOMETRY_READY rect-locks, readonly, mip descriptors, RG targets, ten SM3 texcoords",flush=True)
