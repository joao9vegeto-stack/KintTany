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
void Dev_UpdateTexture(X86*c){
    auto*d=this_device9(c);auto*a=com_this(arg(c,1));auto*b=com_this(arg(c,2));
    if(!d||!a||!b||a==b||a->kind!=K_D3D9TEXTURE||b->kind!=K_D3D9TEXTURE||
       a->dev_d3d!=d->id||b->dev_d3d!=d->id||a->rmask!=b->rmask||a->caps!=b->caps||
       a->d3d_pool!=2||b->d3d_pool!=0){
        ssss_upload_error(c,"resource/pool/format/type",a,b);return;
    }
    const bool cube=a->caps!=0;
    unsigned al=cube?a->pal_flags:unsigned(a->surfaces.size()),bl=cube?b->pal_flags:unsigned(b->surfaces.size());
    if(!al||!bl||al<bl||al>16||bl>16){ssss_upload_error(c,"mip count",a,b);return;}
    if((a->d3d_usage&0x400u)&&!(b->d3d_usage&0x400u)){ssss_upload_error(c,"source autogen",a,b);return;}
    if((b->d3d_usage&0x400u)&&bl>1){ssss_upload_error(c,"autogen regeneration not supported",a,b);return;}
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
