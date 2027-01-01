// Only the private CPU/GPU investigation. The device does not scan guest memory.
static void ssss_source_trace(X86*c, ComObj*tex,unsigned phase,uint32_t src=0){
#if defined(__APPLE__) && !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    if(!tex||tex->width!=256||tex->height!=256||tex->rmask!=0x35545844u||
       !recomp_env("SSSS_FIRST_FRAME"))return;
    static std::unordered_map<uint32_t,unsigned> seen;
    if(seen.size()>=768||(seen[tex->id]&(1u<<phase)))return;
    seen[tex->id]|=1u<<phase;
    uint32_t sp=c->r[R_ESP],bp=c->r[R_EBP];
    fprintf(stderr,"SSSS_DDS_ROUTE phase=%u id=%u view=%08x src=%08x ret=%08x regs=%08x,%08x,%08x,%08x chain=",
        phase,tex->id,tex->identity,src,rd32(sp),c->r[R_ESI],c->r[R_EDI],c->r[R_EBX],c->r[R_ECX]);
    for(int k=0;k<14&&bp>=sp&&bp-sp<65536&&gm_valid(bp,24);k++){
        fprintf(stderr,"%08x(%08x,%08x,%08x,%08x)/",rd32(bp+4),rd32(bp+8),rd32(bp+12),rd32(bp+16),rd32(bp+20));
        uint32_t next=rd32(bp);if(next<=bp)break;bp=next;
    }
    fputc('\n',stderr);
    if(!src)return;
    // #EMB entries are relative to their own offset. Only accept an
    // entry whose offset resolves exactly to this DDS, including size.
    // The portrait pack alone exceeds 16 MiB. Its entries share one container,
    // so try the previous one before searching again.
    static uint32_t container=0;
    for(uint32_t step=16;step<=0x4000000u&&step+65536u<=src;step+=16){
        uint32_t base=src-step;
        if(step==16){if(!container||container>=src||src-container>0x4000000u)continue;base=container;}
        const uint32_t back=src-base;
        if(back<32||rd32(base)!=0x424d4523u)continue;
        uint32_t n=rd32(base+12),table=rd32(base+24),names=rd32(base+28);
        if(!n||n>4096||table>=back||table+8*n>back)continue;
        for(uint32_t i=0;i<n;++i){
            uint32_t ent=base+table+8*i;
            if(rd32(ent)!=src-ent||rd32(ent+4)<65664)continue;
            fprintf(stderr,"SSSS_EMB_ENTRY id=%u base=%08x index=%u count=%u",tex->id,base,i,n);
            if(names&&names<=back&&names+4*n<=back){
                uint32_t s=rd32(base+names+4*i);
                if(s<0x2000000&&gm_valid(base+s,64)){
                    char label[65]={};
                    for(unsigned q=0;q<64;++q){uint8_t v=rd8(base+s+q);if(v<32||v>=127)break;label[q]=char(v);}
                    fprintf(stderr," name=%s",label);
                }
            }
            fputc('\n',stderr);container=base;return;
        }
    }
#else
    (void)c;(void)tex;(void)phase;(void)src;
#endif
}
