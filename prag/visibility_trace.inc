// One page header per draw in the existing submission arena. post_run consumes
// these records after GPU completion and before the arena can be recycled.
static id<MTLTexture> pv_image;
enum { PV_INSTANCE_BYTES=1024*4*4, PV_X=448, PV_Y=192, PV_W=512, PV_H=256, PV_SIZE=PV_W*PV_H*8 };
static int pv_sample(void) {
    uint64_t f=atomic_load(&g_cur_frame);
    // Optional short consecutive-frame capture; ordinary sessions retain the original sampling rate.
    static int init;
    static uint64_t first, count;
    if (!init) {
        const char *a=getenv("DM_PRAG_TRACE_FIRST"), *b=getenv("DM_PRAG_TRACE_COUNT");
        char *end=NULL;
        if (a && *a && *a!='-') { uint64_t x=strtoull(a,&end,10); if (end && !*end && x) first=x; }
        count=8;
        if (b && *b && *b!='-') { uint64_t x=strtoull(b,&end,10); if (end && !*end && x && x<=24) count=x; }
        init=1;
    }
    return f && ((first && f>=first && f-first<count) || f%48 < 2);
}
static int pv_focus(const char *key) {
    return key && (!strcmp(key,"0378a2fec9573850_b") || !strcmp(key,"1407398bf8cd8493_b"));
}
static arena_at pv_new(int kind, const char *key, unsigned extra, id<MTLBuffer> __strong *buf) {
    uint64_t frame=atomic_load(&g_cur_frame);
    static uint64_t first;
    int focus=(kind==5 || kind==6) && pv_focus(key);
    if(focus && !first) first=frame;
    int trace=(kind==6 && focus) ? 1 : focus ? (frame-first<2400 || frame%12==0) : (kind!=6 && pv_sample());
    // #1667 uses a unique instance ticket for residency feedback, even on
    // frames without telemetry. The first 1024 slots retain the trace ABI.
    unsigned nr=0;
    if (kind==9) {
        uint32_t scene=0;
        memcpy(&scene,S.push[1],sizeof scene);
        nr=scene<4096u ? scene:4096u;
        extra=PV_INSTANCE_BYTES+nr*32u;
    }
    arena_at a=arena_take(256+((trace || kind==9)?extra:0),buf);
    memset(a.cpu,0,256+(((trace && (focus || kind==8 || kind==7)) || kind==9)?extra:0));
    uint32_t *p=(uint32_t *)a.cpu;
    p[0]=trace;
    if (kind==9) p[63]=nr;
    if (trace || kind==9) {
        p[5]=(uint32_t)atomic_load(&g_cur_frame);
        p[6]=(uint32_t)g_stat_pass; p[28]=(uint32_t)g_draw_seq;
        strlcpy((char *)(p+40),key,32);
        post((post_op){.kind=POST_PRAG_VIS,.val=p,.mode=(uint32_t)kind});
    }
    return a;
}
// 256-byte header, 10 KiB of bucket samples and writer records, then
// two CPU streams and a ticket + two GPU words for every observed vertex.
enum { PV_LIMIT=131072, PV_BASE=2624 };
static unsigned pv_length(const char *fs) {
    if (!pv_focus(fs) || S.nattr<5) return 0;
    unsigned a=S.attr[3].stream,b=S.attr[4].stream;
    if(a>=16 || b>=16 || a==b || S.attr[3].fmt!=11 || S.attr[4].fmt!=11 ||
       S.attr[3].offset || S.attr[4].offset || S.stream[a].stride!=4 || S.stream[b].stride!=4 ||
       S.stream[a].divisor || S.stream[b].divisor) return 0;
    uint64_t x=S.vbuf[a].address,y=S.vbuf[b].address;
    if(!x || y<=x || ((y|x)&3) || y-x>4*PV_LIMIT || y-x>S.vbuf[b].size ||
       S.vbuf[a].size-(y-x)!=S.vbuf[b].size || y>UINT64_MAX-(y-x)) return 0;
    return (unsigned)((y-x)/4);
}
static void pv_prepare(uint32_t *p,unsigned n) {
    if(!n) return;
    uint64_t addr=S.vbuf[S.attr[3].stream].address;
    uint64_t back=nvn_sparse_backing_span(addr,4);
    uint32_t *d=p+PV_BASE;
    vm_size_t got=0;
    if(nvn_host_readable(addr,8ull*n) &&
       vm_read_overwrite(mach_task_self(),(vm_address_t)addr,8ull*n,(vm_address_t)d,&got)==KERN_SUCCESS &&
       got==8ull*n) p[30]=1;
    else memset(d,0,8ull*n);
    p[29]=n; p[31]=(uint32_t)back; p[32]=(uint32_t)(back>>32);
}
static void pv_finish(const uint32_t *p) {
    unsigned n=p[29];
    if(!n || n>PV_LIMIT) return;
    const uint32_t *d=p+PV_BASE;
    unsigned seen=0,diff=0,zero=0,first=UINT32_MAX;
    uint32_t x=0,y=0,u=0,v=0;
    for(unsigned i=0;i<n;i++){
        const uint32_t *q=d+2*n+3*i;
        if(!q[0]) continue;
        seen++;
        zero+=!q[1];
        if(p[30] && (d[i]!=q[1] || d[n+i]!=q[2])){
            if(!diff){first=i;x=d[i];y=d[n+i];u=q[1];v=q[2];}
            diff++;
        }
    }
    MLOG("[prag-uv41] F%u ind=%x%08x n=%u read=%u backing=%x%08x seen=%u cpu_gpu_diff=%u zero=%u first=%u cpu=%x,%x gpu=%x,%x",
        p[5],p[8],p[7],n,p[30],p[32],p[31],seen,diff,zero,first,x,y,u,v);
}
static void pv_vertex(id<MTL4RenderCommandEncoder> en,const char *fs,uint64_t ind) {
    id<MTLBuffer> b=nil;
    unsigned nvert=pv_length(fs);
    arena_at rec=pv_new(6,fs?fs:"none",10240+20*nvert,&b);
    uint32_t *p=(uint32_t *)rec.cpu;
    enc_r_vbuf(en,12,rec.gpu);
    if (!p[0]) return;
    pv_prepare(p,nvert);
    p[7]=(uint32_t)ind; p[8]=(uint32_t)(ind>>32);
    for (unsigned i=3;i<=4;i++) {
        unsigned st=S.attr[i].stream;
        if (st>=16) continue;
        uint64_t addr=S.vbuf[st].address,n=S.vbuf[st].size;
        uint32_t *r=p+10+8*(i-3);
        r[0]=(uint32_t)addr; r[1]=(uint32_t)(addr>>32); r[2]=(uint32_t)n;
        r[3]=S.stream[st].stride; r[4]=S.attr[i].offset; r[5]=S.attr[i].fmt; r[6]=st;
        if(!addr || !n || addr>UINT64_MAX-n) continue;
        for (uint64_t j=0;j<4096 && j<pv_head;j++) {
            const pv_write *w=&pv_ring[(pv_head-1-j)&4095];
            if (w->lo>=addr+n || w->hi<=addr) continue;
            // Keep up to 12 overlaps per stream for an exact byte-range
            // check once Metal returns the sampled vertex index.
            memcpy((uint8_t *)(p+2112)+(12*(i-3)+r[7])*sizeof(pv_write),w,sizeof(pv_write));
            if (++r[7]>1) { if(r[7]>=12)break; continue; }
            if(i==4 && r[0]==p[10] && r[1]==p[11] && r[2]==p[12]) continue;
            MLOG("[prag-writer] F%u D%u a%u candidate=%s F%u P%llu sub=%llu dst=%llx len=%llu src=%llx",
                p[5],p[28],i,w->op,w->frame,(unsigned long long)w->pass,(unsigned long long)w->sub,
                (unsigned long long)w->lo,(unsigned long long)(w->hi-w->lo),(unsigned long long)w->src);
            break;
        }
    }
}
static void pv_compare(const uint32_t *p,const char *key) {
    typedef struct {uint32_t ind,hi,f,valid[256],v[256][3];} model;
    static model cache[128];
    static os_unfair_lock lock=OS_UNFAIR_LOCK_INIT;
    unsigned n=0,tiny=0,same=0,changed=0,old=0,old2=0;
    os_unfair_lock_lock(&lock);
    model *m=&cache[((p[7]/20u)^p[8])&127u];
    if(!m->f || m->ind!=p[7] || m->hi!=p[8]){
        memset(m,0,sizeof *m);m->ind=p[7];m->hi=p[8];
    }
    unsigned prev=m->f;
    const uint32_t *pick=NULL;
    for(unsigned i=0;i<256;i++){
        const uint32_t *q=p+64+8*i;
        if(!q[0])continue;
        n++;
        tiny+=((q[2]&32767u)<168u && ((q[2]>>16)&32767u)<168u);
        if(!pick)pick=q;
        if(m->valid[i] && m->v[i][0]==q[1]){
            same++;
            if(m->v[i][1]!=q[2] || m->v[i][2]!=q[3]){
                if(!changed){pick=q;old=m->v[i][1];old2=m->v[i][2];}
                changed++;
            }
        }
        if(p[5]>=prev){m->valid[i]=1;memcpy(m->v[i],q+1,12);}
    }
    if(n && p[5]>=prev)m->f=p[5];
    os_unfair_lock_unlock(&lock);
    if (!pick) return;
    if(changed || !prev || p[5]%120==0) for(unsigned i=0;i<2;i++) {
        const uint32_t *r=p+10+8*i;
        uint64_t offset=(uint64_t)r[3]*pick[1]+r[4];
        if (offset+4>r[2]) continue;
        uint64_t addr=((uint64_t)r[1]<<32)+r[0]+offset;
        for(unsigned j=0;j<r[7] && j<12;j++){
            pv_write w;
            memcpy(&w,(const uint8_t *)(p+2112)+(12*i+j)*sizeof w,sizeof w);
            if(w.lo>=addr+4 || w.hi<=addr)continue;
            MLOG("[prag-byte] F%u D%u attr=%u vid=%u addr=%llx candidate=%s F%u P%llu sub=%llu dst=%llx src=%llx",
                 p[5],p[28],3+i,pick[1],(unsigned long long)addr,w.op,w.frame,
                 (unsigned long long)w.pass,(unsigned long long)w.sub,(unsigned long long)w.lo,(unsigned long long)w.src);
            break;
        }
    }
    MLOG("[prag-vertex] F%u P%u D%u ps=%s ind=%x%08x kept=%u tiny=%u prev=%u matched=%u delta=%u vid=%u before=%x,%x raw=%x,%x normal=%x pos=%x,%x,%x a3=%x%08x/%u/%u/%u/%x/s%u/w%u a4=%x%08x/%u/%u/%u/%x/s%u/w%u",
         p[5],p[6],p[28],key,p[8],p[7],n,tiny,prev,same,changed,pick[1],old,old2,pick[2],pick[3],pick[4],pick[5],pick[6],pick[7],
         p[11],p[10],p[12],p[13],p[14],p[15],p[16],p[17],p[19],p[18],p[20],p[21],p[22],p[23],p[24],p[25]);
}
static void pv_outputs(const uint32_t *p,const char *key) {
    typedef struct {uint32_t f,lo,hi,sel,tid[5],near_all;} prior;
    static prior cache[128];
    static os_unfair_lock lock=OS_UNFAIR_LOCK_INIT;
    os_unfair_lock_lock(&lock);
    prior *c=&cache[((p[7]/20u)^p[8])&127u];
    int match=c->f && c->lo==p[7] && c->hi==p[8] && c->sel==p[10];
    unsigned near_all=p[26]*10u>=p[1]*9u;
    unsigned flip=match && near_all!=c->near_all, ids=match && memcmp(c->tid,p+64,20)!=0;
    unsigned prev=match?c->f:0;
    if (!match || p[5]>=c->f) {
        c->lo=p[7];c->hi=p[8];c->sel=p[10];c->f=p[5];c->near_all=near_all;memcpy(c->tid,p+64,20);
    }
    os_unfair_lock_unlock(&lock);
    char buf[400];unsigned off=0;
    for(unsigned i=72;i<108;i++)off+=(unsigned)snprintf(buf+off,sizeof buf-off,"%08x%c",p[i],(i&3)==3?' ':',');
    MLOG("[prag-material39] F%u P%u D%u ps=%s ind=%x%08x xy=%u,%u tiny=%u/%u prev=%u flip=%u id_change=%u tids=%u,%u,%u,%u,%u samples5_mrt4=%s",
         p[5],p[6],p[28],key,p[8],p[7],p[13],p[14],p[26],p[1],prev,flip,ids,p[64],p[65],p[66],p[67],p[68],buf);
}
static void pv_fragment(id<MTL4RenderCommandEncoder> en, const char *key, uint64_t indirect) {
    if (!strcmp(key,"93590d7bd6125d1c_b")) {
        id<MTLBuffer> store=nil;
        arena_at a=pv_new(8,key,3u*128u*sizeof(uint32_t),&store);
        enc_r_args(en,MTLRenderStageFragment,a.gpu,12);
        return;
    }
    if (PV_PAIRED_FRAGMENT) {
        id<MTLBuffer> probe=nil;
        arena_at rec=pv_new(5,key,pv_focus(key)?256:0,&probe);
        uint32_t *p=(uint32_t *)rec.cpu;
        p[7]=(uint32_t)indirect;
        p[8]=(uint32_t)(indirect>>32);
        p[9]=(uint32_t)S.ds.df;
        enc_r_args(en,MTLRenderStageFragment,rec.gpu,12);
        return;
    }
    if (strcmp(key,"6c47597348ba33c1_b") && strcmp(key,"a9c1f9ea0c76a54c_b") && strcmp(key,"4677fd9a4caac3f3_b")) return;
    id<MTLBuffer> b=nil;
    arena_at a=pv_new(2,key,512*40,&b);
    enc_r_args(en,MTLRenderStageFragment,a.gpu,12);
}
static void pv_blit(id<MTL4ComputeCommandEncoder> ce,id<MTLTexture> t,id<MTLBuffer> b,size_t off) {
    MTL4VisibilityOptions opts=resource_vis()|MTL4VisibilityOptionResourceAlias;
    [ce barrierAfterEncoderStages:MTLStageDispatch|MTLStageBlit beforeEncoderStages:MTLStageBlit visibilityOptions:opts];
    enc_b_copy_texture_buffer(ce,t,0,0,MTLOriginMake(PV_X,PV_Y,0),MTLSizeMake(PV_W,PV_H,1),b,off,PV_W*8,PV_SIZE);
    [ce barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageDispatch|MTLStageBlit visibilityOptions:opts];
}
// 16 x 8 tiles of 32 x 32 pixels. One hex digit per tile, 0=none, f=all.
// The same 4 x 4 lattice is measured immediately after raster and in sort.
static void pv_map45(char out[129], const uint32_t *v) {
    for(unsigned i=0;i<128;i++) out[i]="0123456789abcdef"[((v[i]>64?64:v[i])*15u+32u)/64u];
    out[128]=0;
}
// Each sampled slot has its own record, populated on GPU before post_run.
// I = packed instance/LOD, model, rect (xmin,ymin,xmax,ymax LE), old class
// (3 = rejected, bit 2 = near). C = same packed id, total, front, deferred.
// Eight records per line, no device or host addresses in the log.
static void pv_slots47(const uint32_t *p,uint32_t n,char stage) {
    if (n>1024u) n=1024u;
    for(uint32_t start=0;start<n;start+=8u) {
        char block[8*32+1]={0};
        for(uint32_t i=0;i<8u && start+i<n;i++) {
            const uint32_t *r=p+64+4*(start+i);
            snprintf(block+32*i,33,"%08x%08x%08x%08x",r[0],r[1],r[2],r[3]);
        }
        MLOG("[prag-slots47] F%u P%u stage=%c start=%u data=%s",p[5],p[6],stage,start,block);
    }
}
static void pv_complete(volatile uint32_t *data,uint32_t kind) {
    const uint32_t *p=(const uint32_t *)data;
    const char *key=(const char *)(p+40);
    if (kind==8) {
        char blank[129],match[129],diff[129];
        pv_map45(blank,p+64); pv_map45(match,p+192); pv_map45(diff,p+320);
        MLOG("[prag-sort45] F%u P%u both_empty=%u only_scene=%u equal=%u only_vis=%u ulp1=%u ulp2to4=%u far=%u vis_greater=%u coord_diff=%u material=%u fallback=%u blank=%s match=%s diff=%s",
             p[5],p[6],p[13],p[14],p[15],p[16],p[17],p[18],p[19],p[20],p[21],p[22],p[23],blank,match,diff);
        return;
    }
    if (kind==9) {
        p48_complete(p);
        if (!p[0]) return;
        MLOG("[prag-input47] F%u P%u cs=%s scene=%u safe=%u claimed=%u disabled=%u filtered=%u bad_header=%u promoted=%u bounds=%u feedback_oob=%u output=%u digest=%08x rejected=%u near=%u rescued=%u empty_lod=%u switched=%u",
            p[5],p[6],key,p[1],p[2],p[3],p[4],p[7],p[8],p[9],p[10],p[11],p[12],p[13],p[14],p[15],p[16],p[17],p[18]);
        pv_slots47(p,p[12],'I');
        return;
    }
    if (kind==7) {
        if (!strcmp(key,"251426e9d44fd558_b")) {
            MLOG("[prag-cluster47] F%u P%u objects=%u digest=%08x rescued=%u near_hiz=%u",p[5],p[6],p[23],p[39],p[37],p[38]);
            MLOG("[prag-empty48] F%u short=%u offset_zero=%u oversize=%u count_zero_or_bad=%u bad_span=%u",p[5],p[48],p[49],p[50],p[51],p[52]);
            pv_slots47(p,p[23],'C');
        }
        uint32_t sum=(uint32_t)(((uint64_t)p[23]*(p[23]-1u))/2u);
        MLOG("[prag-direct45] F%u P%u cs=%s objects=%u claimed=%u done=%u clusters=%u examined=%u empty=%u bounds=%u groups=%u retest=%u revisited=%u sum=%x expected=%x accepted=%u",
             p[5],p[6],key,p[23],p[24],p[25],p[26],p[27],p[29],p[30],p[31],p[32],p[33],p[35],sum,p[36]);
        MLOG("[prag-emit44] F%u P%u cs=%s slots=%u,%u,%u,%u,%u bad_counter=%u masked=%u advanced=%u bad_store=%u bad_mask=%u later_output=%u",
             p[5],p[6],key,p[12],p[13],p[14],p[15],p[16],p[17],p[18],p[19],p[20],p[21],p[22]);
        return;
    }
    if (kind==6) { pv_finish(p); pv_compare(p,key); return; }
    if (kind==5) {
        if(p[27])pv_outputs(p,key);
        if (p[25]) MLOG("[prag-uv] F%u ps=%s ind=%x%08x tid=%u samples=%u invalid=%u zero=%u weight=%x uv=%x,%x uv0=%x,%x uv1=%x,%x",
            p[5],key,p[8],p[7],p[11],p[1],p[16],p[17],p[18],p[19],p[20],p[21],p[22],p[23],p[24]);
        // The first active pixel owns the sample fields. Counts are per draw.
        if (p[1] || p[2] || (p[5]%480u==0))
            MLOG("[prag-mrt] F%u P%u ps=%s indirect=%x%08x df=%u samples=%u comparisons=%u divergent=%u selector=%x tid=%u red=%x xy=%u,%u",
                 p[5],p[6],key,p[8],p[7],p[9],p[1],p[2],p[3],p[10],p[11],p[12],p[13],p[14]);
    } else if (kind==1) {
        MLOG("[prag-vis] F%u P%u mesh=%s groups=%u triangles=%u empty=%u winding_checks=%u reversed=%u flat=%u nonfinite=%u bad_index=%u bad_clip=%u zero_clip=%u behind=%u inside_xy=%u missing_cluster=%u shared_id_diff=%u",p[5],p[6],key,p[1],p[2],p[3],p[12],p[13],p[14],p[15],p[16],p[17],p[18],p[19],p[20],p[21],p[22]);
    } else if (kind==2) {
        if (key[0]=='6' || key[0]=='a') {
            MLOG("[prag-id44] F%u P%u ps=%s checked=%u builtin_diff=%u alpha_samples=%u",
                 p[5],p[6],key,p[30],p[31],p[1]);
            if (key[0]=='6') return;
        }
        // Hash by pixel + sample site. Compare only repeated hits on the same
        // primitive, selector and material. A change is evidence, not a verdict.
        typedef struct { uint32_t x,y,id,mat,tid,sample,site,selector,u,v; } hit;
        static hit prev[8192];
        static os_unfair_lock lock=OS_UNFAIR_LOCK_INIT;
        unsigned tiny=0,n=MIN(p[1],512u),same=0,tid_delta=0,sample_delta=0;
        const hit *h=(const hit *)(p+64);
        hit note={0}; unsigned old=0;
        os_unfair_lock_lock(&lock);
        for(unsigned j=0;j<n;j++){
            hit v=h[j];
            if(key[0]=='4' && (v.u&0x7fffffff)<0x3727c5ac && (v.v&0x7fffffff)<0x3727c5ac)tiny++;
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
        MLOG("[prag-vis] F%u P%u ps=%s sampled=%u kept=%u matched=%u texture_changes=%u red_changes=%u xy=%u,%u pid=%x material=%u selector=%x site=%u prev_tid=%u tid=%u red_bits=%x uv=%x,%x tiny=%u",p[5],p[6],key,p[1],n,same,tid_delta,sample_delta,note.x,note.y,note.id,note.mat,note.selector,note.site,old,note.tid,note.sample,note.u,note.v,tiny);
    } else if(kind==3) {
        unsigned ids=0,z=0,holes=0,filled=0,covered=0,bad=0,max_id=0; uint32_t h0=0,h1=0;
        if(p[4]){
            const uint32_t *a=p+64,*b=a+PV_SIZE/4;
            uint32_t empty[128]={0};
            for(unsigned y=2;y<PV_H;y+=4) for(unsigned x=2;x<PV_W;x+=4)
                empty[(y>>5)*16+(x>>5)]+=!b[2*(y*PV_W+x)+1];
            char map[129]; pv_map45(map,empty);
            MLOG("[prag-raster45] F%u P%u blank=%s",p[5],p[6],map);
            for(unsigned i=0;i<PV_SIZE/4;i+=2){
                if (b[i+1]) {
                    covered++;
                    bad+=(b[i]&127u)>=126u;
                    if (max_id<b[i]) max_id=b[i];
                }
                ids+=a[i]!=b[i]; z+=a[i+1]!=b[i+1];
                holes+=a[i+1] && !b[i+1]; filled+=!a[i+1] && b[i+1];
                h0=(h0^a[i])*16777619u; h1=(h1^b[i])*16777619u;
            }
        }
        MLOG("[prag-vis] F%u P%u cs=%s grid=%u,%u,%u ran=%u roi=%u ids=%u depth=%u to_zero=%u from_zero=%u hashes=%08x/%08x covered=%u invalid_pid=%u max_id=%x",p[5],p[6],key,p[8],p[9],p[10],p[1],p[4],ids,z,holes,filled,h0,h1,covered,bad,max_id);
    } else if(kind==4) {
        const uint32_t *q=(const uint32_t *)(uintptr_t)(((uint64_t)p[9]<<32)|p[8]);
        MLOG("[prag-vis] F%u P%u indirect mesh=%s count=%u first=%u grid=%u,%u,%u",p[5],p[6],key,q[8],q[9],q[4],q[5],q[6]);
    }
}
