// One page header per draw in the existing submission arena. post_run consumes
// these records after GPU completion and before the arena can be recycled.
static id<MTLTexture> pv_image;
enum { PV_X=448, PV_Y=192, PV_W=512, PV_H=256, PV_SIZE=PV_W*PV_H*8 };
static int pv_sample(void) {
    uint64_t f=atomic_load(&g_cur_frame);
    return f && f%48 < 2;
}
static arena_at pv_new(int kind, const char *key, unsigned extra, id<MTLBuffer> __strong *buf) {
    int trace=pv_sample();
    arena_at a=arena_take(256+(trace?extra:0),buf);
    memset(a.cpu,0,256);
    uint32_t *p=(uint32_t *)a.cpu;
    p[0]=trace;
    if (trace) {
        p[5]=(uint32_t)atomic_load(&g_cur_frame);
        p[6]=(uint32_t)g_stat_pass;
        strlcpy((char *)(p+40),key,32);
        post((post_op){.kind=POST_PRAG_VIS,.val=p,.mode=(uint32_t)kind});
    }
    return a;
}
static void pv_fragment(id<MTL4RenderCommandEncoder> en, const char *key, uint64_t indirect) {
    if (PV_PAIRED_FRAGMENT) {
        id<MTLBuffer> probe=nil;
        arena_at rec=pv_new(5,key,0,&probe);
        uint32_t *p=(uint32_t *)rec.cpu;
        p[7]=(uint32_t)indirect;
        p[8]=(uint32_t)(indirect>>32);
        p[9]=(uint32_t)S.ds.df;
        enc_r_args(en,MTLRenderStageFragment,rec.gpu,12);
        return;
    }
    if (strcmp(key,"a9c1f9ea0c76a54c_b") && strcmp(key,"4677fd9a4caac3f3_b")) return;
    id<MTLBuffer> b=nil;
    arena_at a=pv_new(2,key,512*32,&b);
    enc_r_args(en,MTLRenderStageFragment,a.gpu,12);
}
static void pv_blit(id<MTL4ComputeCommandEncoder> ce,id<MTLTexture> t,id<MTLBuffer> b,size_t off) {
    MTL4VisibilityOptions opts=resource_vis()|MTL4VisibilityOptionResourceAlias;
    [ce barrierAfterEncoderStages:MTLStageDispatch|MTLStageBlit beforeEncoderStages:MTLStageBlit visibilityOptions:opts];
    enc_b_copy_texture_buffer(ce,t,0,0,MTLOriginMake(PV_X,PV_Y,0),MTLSizeMake(PV_W,PV_H,1),b,off,PV_W*8,PV_SIZE);
    [ce barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageDispatch|MTLStageBlit visibilityOptions:opts];
}
static void pv_complete(volatile uint32_t *data,uint32_t kind) {
    const uint32_t *p=(const uint32_t *)data;
    const char *key=(const char *)(p+40);
    if (kind==5) {
        if (p[25]) MLOG("[prag-uv] F%u ps=%s ind=%x%08x tid=%u samples=%u invalid=%u zero=%u weight=%x uv=%x,%x uv0=%x,%x uv1=%x,%x",
            p[5],key,p[8],p[7],p[11],p[1],p[16],p[17],p[18],p[19],p[20],p[21],p[22],p[23],p[24]);
        // The first active pixel owns the sample fields. Counts are per draw.
        if (p[1] || p[2] || (p[5]%480u==0))
            MLOG("[prag-mrt] F%u P%u ps=%s indirect=%x%08x df=%u samples=%u comparisons=%u divergent=%u selector=%x tid=%u red=%x xy=%u,%u",
                 p[5],p[6],key,p[8],p[7],p[9],p[1],p[2],p[3],p[10],p[11],p[12],p[13],p[14]);
    } else if (kind==1) {
        MLOG("[prag-vis] F%u P%u mesh=%s groups=%u triangles=%u empty=%u winding_checks=%u reversed=%u flat=%u nonfinite=%u",p[5],p[6],key,p[1],p[2],p[3],p[12],p[13],p[14],p[15]);
    } else if (kind==2) {
        // Hash by pixel + sample site. Compare only repeated hits on the same
        // primitive, selector and material. A change is evidence, not a verdict.
        typedef struct { uint32_t x,y,id,mat,tid,sample,site,selector; } hit;
        static hit prev[8192];
        static os_unfair_lock lock=OS_UNFAIR_LOCK_INIT;
        unsigned n=MIN(p[1],512u),same=0,tid_delta=0,sample_delta=0;
        const hit *h=(const hit *)(p+64);
        hit note={0}; unsigned old=0;
        os_unfair_lock_lock(&lock);
        for(unsigned j=0;j<n;j++){
            hit v=h[j];
            unsigned ix=((v.x>>3)*167u+(v.y>>3)*43u+v.site*131u)&4095u;
            hit *w=&prev[ix+(key[0]=='4'?4096:0)];
            if (w->site==v.site && w->x==v.x && w->y==v.y && w->id==v.id && w->mat==v.mat && w->selector==v.selector){
                same++; sample_delta+=w->sample!=v.sample;
                if(w->tid!=v.tid){tid_delta++;note=v;old=w->tid;}
            }
            *w=v;
        }
        os_unfair_lock_unlock(&lock);
        if(!tid_delta && n) note=h[0];
        MLOG("[prag-vis] F%u P%u ps=%s sampled=%u kept=%u matched=%u texture_changes=%u red_changes=%u xy=%u,%u pid=%x material=%u selector=%x site=%u prev_tid=%u tid=%u red_bits=%x",p[5],p[6],key,p[1],n,same,tid_delta,sample_delta,note.x,note.y,note.id,note.mat,note.selector,note.site,old,note.tid,note.sample);
    } else if(kind==3) {
        unsigned ids=0,z=0,holes=0,filled=0; uint32_t h0=0,h1=0;
        if(p[4]){
            const uint32_t *a=p+64,*b=a+PV_SIZE/4;
            for(unsigned i=0;i<PV_SIZE/4;i+=2){
                ids+=a[i]!=b[i]; z+=a[i+1]!=b[i+1];
                holes+=a[i+1] && !b[i+1]; filled+=!a[i+1] && b[i+1];
                h0=(h0^a[i])*16777619u; h1=(h1^b[i])*16777619u;
            }
        }
        MLOG("[prag-vis] F%u P%u cs=%s grid=%u,%u,%u ran=%u roi=%u ids=%u depth=%u to_zero=%u from_zero=%u hashes=%08x/%08x",p[5],p[6],key,p[8],p[9],p[10],p[1],p[4],ids,z,holes,filled,h0,h1);
    } else if(kind==4) {
        const uint32_t *q=(const uint32_t *)(uintptr_t)(((uint64_t)p[9]<<32)|p[8]);
        MLOG("[prag-vis] F%u P%u indirect mesh=%s count=%u first=%u grid=%u,%u,%u",p[5],p[6],key,q[8],q[9],q[4],q[5],q[6]);
    }
}
