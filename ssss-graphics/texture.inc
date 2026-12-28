// D3DX9 texture helper subset, using real D3D9 COM resources and guest data.
// Microsoft D3DXCreateTexture / CubeTexture and memory Ex contracts.
// DDS: exact-size, exact-format legacy BGRA/XRGB and DXT1..5; no resampling,
// conversion, missing mip generation, or color key. Unsupported requests fail.
static constexpr uint32_t ssss_default=0xffffffffu,ssss_nonpow2=0xfffffffeu;
static constexpr uint32_t ssss_invalid=0x8876086cu,ssss_unavailable=0x8876086au;
static constexpr uint32_t ssss_badimage=0x88760b59u;
static bool ssss_dx_range(uint32_t p,uint64_t n){
    return p>=0x10000&&n<=GUEST_SIZE&&uint64_t(p)+n<=GUEST_SIZE;
}
static unsigned ssss_mips(uint32_t w,uint32_t h){
    unsigned n=1;for(uint32_t d=std::max(w,h);d>1;d>>=1)++n;return n;
}
static uint64_t ssss_texbytes(uint32_t w,uint32_t h,uint32_t fmt){
    uint32_t b=dxt_block_bytes(fmt);
    return b?uint64_t((w+3)/4)*((h+3)/4)*b:uint64_t(w)*h*4;
}
static bool ssss_fmt(uint32_t f){return f==21||f==22||dxt_block_bytes(f)!=0;}
static uint32_t ssss_create_resource(X86*c,bool cube,uint32_t dev,uint32_t w,uint32_t h,
                                    uint32_t levels,uint32_t usage,uint32_t fmt,uint32_t pool,
                                    uint32_t out){
    if(!ssss_dx_range(out,4))return ssss_invalid;
    wr32(out,0);
    auto *d=com_this(dev);
    if(!d||d->kind!=K_D3D9DEVICE||d->d3d_version!=9||!w||!h||w>8192||h>8192||
       (cube&&w!=h)||!levels||levels>ssss_mips(w,h)||pool>3)return ssss_invalid;
    if(!ssss_fmt(fmt)||(usage&~0x201u)||(usage&&pool!=0)||(usage&&dxt_block_bytes(fmt)))return ssss_unavailable;
    uint64_t bytes=0;
    for(uint32_t l=0;l<levels;++l)bytes+=ssss_texbytes(std::max(w>>l,1u),std::max(h>>l,1u),fmt);
    if(bytes*(cube?6:1)>128ull*1024*1024)return 0x8007000eu;
    // Original device methods expect the COM this pointer as arg0. Use a
    // private guest scratch frame, preserving the calling import's x86 stack.
    uint32_t stack=heap_alloc(40,true);
    if(!stack)return 0x8007000eu;
    X86 tmp=*c;tmp.r[R_ESP]=stack;
    const uint32_t a2[]={dev,w,h,levels,usage,fmt,pool,out,0};
    const uint32_t ac[]={dev,w,levels,usage,fmt,pool,out,0};
    const uint32_t*args=cube?ac:a2;
    for(unsigned i=0;i<(cube?8u:9u);++i)wr32(stack+4+4*i,args[i]);
    if(cube)Dev_CreateCubeTexture(&tmp);else Dev_CreateTexture(&tmp);
    heap_free(stack);
    uint32_t hr=tmp.r[R_EAX];
    if(hr)return hr;
    auto*tex=com_this(rd32(out));
    if(!tex||tex->kind!=K_D3D9TEXTURE){wr32(out,0);return 0x8007000eu;}
    // The base device allocator can return a short chain after allocation
    // failure. Never report a partially allocated texture as successful.
    if(!cube){
        bool complete=tex->surfaces.size()==levels;
        for(uint32_t l=0;complete&&l<levels;++l){
            auto*s=texture_level(tex,l);
            complete=s&&s->blob.size()==ssss_texbytes(std::max(w>>l,1u),std::max(h>>l,1u),fmt);
        }
        if(!complete){com_release(tex);wr32(out,0);return 0x8007000eu;}
    }
    return 0;
}
template<bool Cube> static void ssss_create_empty(X86*c){
    uint32_t dev=arg(c,0),w=arg(c,1),h=Cube?w:arg(c,2),shift=Cube?0:1;
    uint32_t levels=arg(c,2+shift),usage=arg(c,3+shift),fmt=arg(c,4+shift),pool=arg(c,5+shift),out=arg(c,6+shift);
    if(w==ssss_default&&h==ssss_default)w=h=256;
    else if(w==ssss_default)w=h;
    else if(h==ssss_default)h=w;
    w=std::max(w,1u);h=std::max(h,1u);
    if(!levels||levels==ssss_default)levels=ssss_mips(w,h);
    if(!fmt)fmt=21;
    set_eax(c,ssss_create_resource(c,Cube,dev,w,h,levels,usage,fmt,pool,out));
}
struct SsssDDS{
    uint32_t w=0,h=0,mips=0,fmt=0;
    bool cube=false;
    struct Level{uint32_t off,n;};
    std::vector<Level> levels;
};
static bool ssss_parse_dds(uint32_t src,uint32_t size,bool cube,SsssDDS& d){
    if(size<128||size>256u*1024u*1024u||!ssss_dx_range(src,size))return false;
    auto r=[&](uint32_t offset){return rd32(src+offset);};
    if(r(0)!=0x20534444u||r(4)!=124||r(76)!=32)return false;
    uint32_t flags=r(8),pf=r(80),caps2=r(112);
    if((flags&0x1007)!=0x1007||(caps2&0x200000u)||r(24)>1)return false;
    d.w=r(16);d.h=r(12);d.mips=(flags&0x20000u)?r(28):1;d.cube=(caps2&0x200u)!=0;
    if(d.cube!=cube||(cube&&((caps2&0xfc00u)!=0xfc00u||d.w!=d.h))||
       !d.w||!d.h||d.w>8192||d.h>8192||!d.mips||d.mips>ssss_mips(d.w,d.h))return false;
    if(pf&4){d.fmt=r(84);if(!dxt_block_bytes(d.fmt))return false;}
    else if((pf&0x40)&&r(88)==32&&r(92)==0x00ff0000&&r(96)==0x0000ff00&&r(100)==0x000000ff){
        if(r(104)==0xff000000u&&(pf&1))d.fmt=21;
        else if(!r(104)&&!(pf&1))d.fmt=22;
        else return false;
        if((flags&8)&&r(20)!=d.w*4)return false; // reject padded rows
    }else return false;
    uint64_t off=128;
    for(unsigned face=0;face<(cube?6u:1u);++face)for(uint32_t l=0;l<d.mips;++l){
        uint64_t n=ssss_texbytes(std::max(d.w>>l,1u),std::max(d.h>>l,1u),d.fmt);
        if(off+n>size)return false;
        d.levels.push_back({uint32_t(off),uint32_t(n)});off+=n;
    }
    return true;
}
template<bool Cube> static void ssss_dds_memory(X86*c){
    uint32_t dev=arg(c,0),src=arg(c,1),size=arg(c,2),w=arg(c,3),h=Cube?w:arg(c,4),shift=Cube?0:1;
    uint32_t levels=arg(c,4+shift),usage=arg(c,5+shift),fmt=arg(c,6+shift),pool=arg(c,7+shift),
        filter=arg(c,8+shift),mipfilter=arg(c,9+shift),key=arg(c,10+shift),info=arg(c,11+shift),
        out=arg(c,13+shift);
    if(!ssss_dx_range(out,4)||(info&&!ssss_dx_range(info,28))){set_eax(c,ssss_invalid);return;}
    // Don't let output writes overlap the source bytes.
    if(ssss_dx_range(src,size)&&((uint64_t(out)<uint64_t(src)+size&&uint64_t(src)<uint64_t(out)+4)||
       (info&&uint64_t(info)<uint64_t(src)+size&&uint64_t(src)<uint64_t(info)+28))){set_eax(c,ssss_invalid);return;}
    wr32(out,0);SsssDDS d;
    if(!ssss_parse_dds(src,size,Cube,d)){set_eax(c,ssss_badimage);return;}
    auto dim=[](uint32_t wanted,uint32_t actual){return !wanted||wanted==ssss_default||wanted==ssss_nonpow2||wanted==actual;};
    // No colorspace transforms, mip skipping or synthesized mips.
    auto simple=[](uint32_t f){return f==ssss_default||(f>=1&&f<=5);};
    if(!dim(w,d.w)||!dim(h,d.h)||(fmt&&fmt!=d.fmt)||key||!simple(filter)||!simple(mipfilter)){
        set_eax(c,ssss_unavailable);return;
    }
    if(!levels||levels==ssss_default)levels=d.mips;
    if(levels>d.mips){set_eax(c,ssss_unavailable);return;}
    uint32_t hr=ssss_create_resource(c,Cube,dev,d.w,d.h,levels,usage,d.fmt,pool,out);
    if(hr){set_eax(c,hr);return;}
    auto*tex=com_this(rd32(out));
    for(unsigned face=0;face<(Cube?6u:1u);++face)for(uint32_t l=0;l<levels;++l){
        auto*s=Cube?cube_face(tex,face,l):texture_level(tex,l);
        const auto& lv=d.levels[face*d.mips+l];
        uint32_t p=s&&s->blob.size()==lv.n?stage_lock(s):0;
        if(!p){com_release(tex);wr32(out,0);set_eax(c,0x8007000eu);return;}
        memcpy(gm_ptr(p),gm_ptr(src+lv.off),lv.n);stage_unlock(s);
    }
    if(info){
        const uint32_t fields[]={d.w,d.h,1,d.mips,d.fmt,Cube?5u:3u,4};
        for(unsigned i=0;i<7;++i)wr32(info+4*i,fields[i]);
    }
    set_eax(c,0);
}
