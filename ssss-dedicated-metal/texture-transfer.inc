// Real copies, with matching D3D9 types/pools/formats and checked bounds.
static ComObj *cube_face(ComObj*,uint32_t,uint32_t);
static void ssss_upload_error(X86*c,const char*reason,ComObj*a,ComObj*b){
    static unsigned count=0;
    if(count++<24)fprintf(stderr,"SSSS_TEXTURE_UPLOAD_REJECT %s src=%u fmt=%08x pool=%u type=%u levels=%zu dst=%u fmt=%08x pool=%u type=%u levels=%zu\n",
        reason,a?a->id:0,a?a->rmask:0,a?a->d3d_pool:0,a?a->caps:0,a?a->surfaces.size():0,
        b?b->id:0,b?b->rmask:0,b?b->d3d_pool:0,b?b->caps:0,b?b->surfaces.size():0);
    com_ret(c,D3DERR_INVALIDCALL);
}
static bool ssss_level_ok(ComObj*x,ComObj*y){
    return x&&y&&x!=y&&x->width==y->width&&x->height==y->height&&x->rmask==y->rmask&&
        x->pitch==y->pitch&&x->blob.size()==y->blob.size()&&!x->lock_count&&!y->lock_count&&
        !x->blob.empty()&&resource_bytes(x)&&resource_bytes(y);
}
static void ssss_level_copy(ComObj*x,ComObj*y){
    memcpy(resource_bytes(y),resource_bytes(x),x->blob.size());
    if(resource_bytes(y)!=y->blob.data())memcpy(y->blob.data(),resource_bytes(x),x->blob.size());
    gpu_after_unlock(y,0,(uint32_t)y->blob.size());d9_raster_invalidate(y->id);
}
// SSSS compatibility: the device actually requests SYSTEMMEM -> MANAGED
// from one top-level image to a complete mip chain. Not generic D3D9
// UpdateTexture behavior. Only byte-channel formats with checked storage.
static unsigned ssss_mip_channels(uint32_t fmt){
    switch(fmt){case 21:case 22:return 4;case 28:case 50:return 1;default:return 0;}
}
static bool ssss_mip_storage(ComObj*s,unsigned channels){
    return s&&channels&&s->width&&s->height&&!s->lock_count&&
        uint64_t(s->width)*channels<=s->pitch&&
        uint64_t(s->pitch)*s->height<=s->blob.size()&&resource_bytes(s);
}
static bool ssss_mip_pair(ComObj*a,ComObj*b,unsigned channels){
    return ssss_mip_storage(a,channels)&&ssss_mip_storage(b,channels)&&
        a->rmask==b->rmask&&b->width==std::max(1u,a->width/2)&&b->height==std::max(1u,a->height/2);
}
static void ssss_mip_down(ComObj*a,ComObj*b,unsigned channels){
    const uint8_t*src=resource_bytes(a);uint8_t*dst=resource_bytes(b);
    // Area filter also covers the last row/column of odd-size images.
    for(uint32_t y=0;y<b->height;++y)for(uint32_t x=0;x<b->width;++x){
        uint32_t x0=uint32_t(uint64_t(x)*a->width/b->width),x1=uint32_t(uint64_t(x+1)*a->width/b->width);
        uint32_t y0=uint32_t(uint64_t(y)*a->height/b->height),y1=uint32_t(uint64_t(y+1)*a->height/b->height);
        for(unsigned c=0;c<channels;++c){
            unsigned sum=0,n=0;
            for(uint32_t yy=y0;yy<y1;++yy)for(uint32_t xx=x0;xx<x1;++xx){sum+=src[size_t(yy)*a->pitch+size_t(xx)*channels+c];++n;}
            dst[size_t(y)*b->pitch+size_t(x)*channels+c]=uint8_t((sum+n/2)/n);
        }
    }
    if(dst!=b->blob.data())memcpy(b->blob.data(),dst,b->blob.size());
    gpu_after_unlock(b,0,uint32_t(b->blob.size()));d9_raster_invalidate(b->id);
}
static bool ssss_mip_chain(ComObj*b,bool generate){
    if(!b||b->kind!=K_D3D9TEXTURE||b->caps||(b->d3d_usage&3u))return false;
    unsigned channels=ssss_mip_channels(b->rmask);
    if(!channels||b->surfaces.empty()||b->surfaces.size()>16)return false;
    auto*prev=com_get(b->surfaces[0]);
    if(!ssss_mip_storage(prev,channels))return false;
    for(size_t l=1;l<b->surfaces.size();++l){
        auto*next=com_get(b->surfaces[l]);if(!ssss_mip_pair(prev,next,channels))return false;prev=next;
    }
    if(generate)for(size_t l=1;l<b->surfaces.size();++l)
        ssss_mip_down(com_get(b->surfaces[l-1]),com_get(b->surfaces[l]),channels);
    return true;
}
void Dev_UpdateTexture(X86*c){
    auto*d=this_device9(c);auto*a=com_this(arg(c,1));auto*b=com_this(arg(c,2));
    if(!d||!a||!b||a==b||a->kind!=K_D3D9TEXTURE||b->kind!=K_D3D9TEXTURE||
       a->dev_d3d!=d->id||b->dev_d3d!=d->id||a->rmask!=b->rmask||a->caps!=b->caps||
       a->d3d_pool!=2||(b->d3d_pool!=0&&b->d3d_pool!=1)||(b->d3d_pool==1&&(b->d3d_usage&3u))){
        ssss_upload_error(c,"resource/pool/format/type",a,b);return;
    }
    const bool cube=a->caps!=0;
    unsigned al=cube?a->pal_flags:unsigned(a->surfaces.size()),bl=cube?b->pal_flags:unsigned(b->surfaces.size());
    if(!al||!bl||al>16||bl>16){ssss_upload_error(c,"mip count",a,b);return;}
    const bool regenerate=(b->d3d_pool==1||(b->d3d_usage&0x400u))&&!cube&&al==1&&bl>1;
    if(regenerate){
        auto*x=com_get(a->surfaces[0]);auto*y=com_get(b->surfaces[0]);
        if(!ssss_level_ok(x,y)||!ssss_mip_chain(b,false)){
            ssss_upload_error(c,"managed top-level/mip storage",a,b);return;
        }
        ssss_level_copy(x,y);ssss_mip_chain(b,true);
        static unsigned count=0;
        if(count++<24)fprintf(stderr,"SSSS_TEXTURE_MIP_RECOVERED pool=%u levels=%u fmt=%08x size=%ux%u\n",b->d3d_pool,bl,b->rmask,b->width,b->height);
        com_ret(c,D3D_OK9);return;
    }
    if(al<bl){ssss_upload_error(c,"mip count",a,b);return;}
    if((a->d3d_usage&0x400u)&&!(b->d3d_usage&0x400u)){ssss_upload_error(c,"source autogen",a,b);return;}
    if((b->d3d_usage&0x400u)&&bl>1){ssss_upload_error(c,"autogen regeneration not supported for this layout",a,b);return;}
    unsigned first=al-bl,faces=cube?6:1;
    std::vector<std::pair<ComObj*,ComObj*>> copies;
    for(unsigned l=0;l<bl;++l)for(unsigned face=0;face<faces;++face){
        auto*x=cube?cube_face(a,face,first+l):com_get(a->surfaces[first+l]);
        auto*y=cube?cube_face(b,face,l):com_get(b->surfaces[l]);
        if(!ssss_level_ok(x,y)){ssss_upload_error(c,"mip storage/dimensions/lock",a,b);return;}
        copies.emplace_back(x,y);
    }
    uint64_t bytes=0;for(auto&v:copies){ssss_level_copy(v.first,v.second);bytes+=v.first->blob.size();}
    static unsigned count=0;if(count++<24)fprintf(stderr,"SSSS_TEXTURE_UPLOAD_OK type=%s levels=%u faces=%u bytes=%llu format=%08x\n",cube?"cube":"2d",bl,faces,(unsigned long long)bytes,a->rmask);
    com_ret(c,D3D_OK9);
}
void Dev_UpdateSurface(X86*c){
    auto*d=this_device9(c);auto*a=com_this(arg(c,1));auto*b=com_this(arg(c,3));
    if(!d||!a||!b||a==b||a->kind!=K_D3D9SURFACE||b->kind!=K_D3D9SURFACE||
        a->dev_d3d!=d->id||b->dev_d3d!=d->id||a->d3d_pool!=2||b->d3d_pool!=0||
        a->rmask!=b->rmask||a->lock_count||b->lock_count||a->samples>1||b->samples>1||
        !resource_bytes(a)||!resource_bytes(b)){
        ssss_upload_error(c,"UpdateSurface resource",a,b);return;
    }
    int64_t l=0,t=0,rr=a->width,bb=a->height,x=0,y=0;
    uint32_t rect=arg(c,2),point=arg(c,4);
    if(rect){
        if(!gm_valid(rect,16)){ssss_upload_error(c,"source rect",a,b);return;}
        l=int32_t(rd32(rect));t=int32_t(rd32(rect+4));rr=int32_t(rd32(rect+8));bb=int32_t(rd32(rect+12));
    }
    if(point){if(!gm_valid(point,8)){ssss_upload_error(c,"destination point",a,b);return;}x=int32_t(rd32(point));y=int32_t(rd32(point+4));}
    if(l<0||t<0||rr<=l||bb<=t||rr>a->width||bb>a->height||x<0||y<0||x+rr-l>b->width||y+bb-t>b->height){
        ssss_upload_error(c,"surface bounds",a,b);return;
    }
    uint64_t unit=format_bytes(a->rmask),cols=rr-l,rows=bb-t;
    if(uint32_t block=dxt_block_bytes(a->rmask)){
        if((l|t|x|y)&3||((rr&3)&&rr!=a->width)||((bb&3)&&bb!=a->height)||
           (((x+rr-l)&3)&&x+rr-l!=b->width)||(((y+bb-t)&3)&&y+bb-t!=b->height)){
            ssss_upload_error(c,"compressed block alignment",a,b);return;
        }
        unit=block;cols=(cols+3)/4;rows=(rows+3)/4;l/=4;t/=4;x/=4;y/=4;
    }
    uint64_t bytes=cols*unit,sa=uint64_t(t)*a->pitch+uint64_t(l)*unit,da=uint64_t(y)*b->pitch+uint64_t(x)*unit;
    if(!bytes||!rows||uint64_t(l)*unit+bytes>a->pitch||uint64_t(x)*unit+bytes>b->pitch||
        sa+(rows-1)*a->pitch+bytes>a->blob.size()||da+(rows-1)*b->pitch+bytes>b->blob.size()){
        ssss_upload_error(c,"surface byte bounds",a,b);return;
    }
    gpu_before_lock(b);
    for(uint64_t row=0;row<rows;++row){
        auto*dst=resource_bytes(b)+da+row*b->pitch;
        memcpy(dst,resource_bytes(a)+sa+row*a->pitch,size_t(bytes));
        if(resource_bytes(b)!=b->blob.data())memcpy(b->blob.data()+da+row*b->pitch,dst,size_t(bytes));
    }
    gpu_after_unlock(b,0,(uint32_t)b->blob.size());d9_raster_invalidate(b->id);
    com_ret(c,D3D_OK9);
}

// Checked real ColorFill and GetRenderTargetData. The old stubs returned
// success without touching the pixels. Only 32-bit ARGB/XRGB is supported
// here; other formats are rejected explicitly rather than inventing bytes.
static bool ssss_argb_surface(ComObj*s){
    return s&&s->kind==K_D3D9SURFACE&&(s->rmask==21||s->rmask==22)&&ssss_mip_storage(s,4);
}
void Dev_ColorFill(X86*c){
    auto*d=this_device9(c);auto*s=com_this(arg(c,1));uint32_t rect=arg(c,2),color=arg(c,3);
    if(!d||!ssss_argb_surface(s)||s->dev_d3d!=d->id||s->d3d_pool!=0||(s->d3d_usage&2u)){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    int32_t q[4]={0,0,int32_t(s->width),int32_t(s->height)};
    if(rect){if(!gm_valid(rect,16)){com_ret(c,D3DERR_INVALIDCALL);return;}for(int i=0;i<4;++i)q[i]=int32_t(rd32(rect+i*4));}
    if(q[0]<0||q[1]<0||q[2]>int32_t(s->width)||q[3]>int32_t(s->height)||q[2]<=q[0]||q[3]<=q[1]){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    if(s->rmask==22)color|=0xff000000u;
    if(gpu_on()&&(s->d3d_usage&1u)){
        auto ref=surface_ref(s);auto*owner=com_get(ref.id);
        if(!owner){com_ret(c,D3DERR_INVALIDCALL);return;}
        gpu_sync(owner);HostD9Target t{};t.color[0]=ref;
        int32_t vp[4]={0,0,int32_t(s->width),int32_t(s->height)};
        const bool whole=q[0]==0&&q[1]==0&&q[2]==vp[2]&&q[3]==vp[3];
        host_d9_clear(&t,vp,whole?0:1,whole?nullptr:q,1,color,1.f,0);
        gpu_drawn_into(s);
    }else{
        uint8_t*dst=resource_bytes(s);
        for(int32_t y=q[1];y<q[3];++y)for(int32_t x=q[0];x<q[2];++x)
            memcpy(dst+size_t(y)*s->pitch+size_t(x)*4,&color,4);
        if(dst!=s->blob.data())memcpy(s->blob.data(),dst,s->blob.size());
        gpu_after_unlock(s,0,uint32_t(s->blob.size()));d9_raster_invalidate(s->id);
    }
    static unsigned trace=0;if(trace++<16)fprintf(stderr,"SSSS_COLORFILL_OK id=%u color=%08x\n",s->id,color);
    com_ret(c,D3D_OK9);
}
void Dev_GetRenderTargetData(X86*c){
    auto*d=this_device9(c);auto*s=com_this(arg(c,1));auto*t=com_this(arg(c,2));
    if(!d||!ssss_argb_surface(s)||!ssss_argb_surface(t)||s->dev_d3d!=d->id||t->dev_d3d!=d->id||
        s->d3d_pool!=0||!(s->d3d_usage&1u)||s->samples>1||t->d3d_pool!=2||!ssss_level_ok(s,t)){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    if(gpu_on()){
        auto ref=surface_ref(s);auto*owner=com_get(ref.id);
        if(!owner){com_ret(c,D3DERR_INVALIDCALL);return;}gpu_sync(owner);
        if(!host_d9_texture_read(ref.id,ref.face,ref.level,t->blob.data(),t->pitch)){
            com_ret(c,D3DERR_INVALIDCALL);return;
        }
        auto*dst=resource_bytes(t);if(dst!=t->blob.data())memcpy(dst,t->blob.data(),t->blob.size());
        gpu_after_unlock(t,0,uint32_t(t->blob.size()));d9_raster_invalidate(t->id);
    }else ssss_level_copy(s,t);
    static unsigned trace=0;if(trace++<16)fprintf(stderr,"SSSS_RENDERTARGET_READBACK_OK src=%u dst=%u\n",s->id,t->id);
    com_ret(c,D3D_OK9);
}
