"""Run the actual patched C helpers with synthetic mapped pools and write spans."""
from pathlib import Path
import os, platform, subprocess, sys, tempfile

HEAD = r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <stdatomic.h>
#include <string.h>
static uint64_t g_gw_all;
typedef struct {uint64_t ind, mdi_cnt; int32_t first,count,instances,base_instance;} p_draw;
typedef struct {uint64_t ind,mdi_cnt,ibuf; int32_t count,itype,base_vertex,instances,base_instance;} p_draw_idx;
typedef struct {int nv; struct {int nvn;} v[32];} nvn_refl;
static struct {struct {uint32_t on,index;} restart; struct {uint32_t stride,divisor;} stream[16];
    struct {uint32_t offset; int fmt,stream;} attr[32]; int nattr;} S;
static int gpu_written;
static const uint8_t *index_cpu_view(const p_draw_idx *di) {
    return !di || di->ind || di->mdi_cnt || di->count <= 0 || !di->ibuf || (unsigned)di->itype>2 || gpu_written ? NULL : (const uint8_t *)(uintptr_t)di->ibuf;
}
static void ix_minmax(const void *p,int isz,int32_t count,uint32_t *mn,uint32_t *mx) {
    *mn=UINT32_MAX; *mx=0;
    for(int32_t i=0;i<count;i++){uint32_t x=0;memcpy(&x,(const uint8_t*)p+(size_t)i*isz,(size_t)isz);if(x<*mn)*mn=x;if(x>*mx)*mx=x;}
}
static int vattr_bytes(int f){return f==1?4:0;}
static int vstream_last(int st,const p_draw *dw,const p_draw_idx *di,uint64_t *last){
    (void)st;
    if((dw&&(dw->ind||dw->mdi_cnt))||(di&&(di->ind||di->mdi_cnt))||!dw||dw->first<0||dw->count<=0)return 0;
    *last=(uint64_t)dw->first+(uint64_t)dw->count-1;return 1;
}
static uint64_t pool_lo=0x100000000ull,pool_hi=0x100001000ull;
static int resident=1;
static int mtl_pool_span(uint64_t a,uint64_t *lo,uint64_t *hi){
    if(a<pool_lo||a>=pool_hi)return 0;*lo=pool_lo;*hi=pool_hi;return 1;
}
static int mtl_gpu_addr(uint64_t a,uint64_t n,void **b,uint64_t *o,uint64_t *gpu) {
    if(!resident||a<pool_lo||a>=pool_hi||!n||n>pool_hi-a)return 0;
    *b=(void*)(uintptr_t)1;*o=a-pool_lo;*gpu=a+0x100;return 1;
}
'''
MAIN = r'''
int main(void){
    unsigned n=0;int sorted=1;
    n=prag_gw_push((int)n,&sorted,20,30);
    n=prag_gw_push((int)n,&sorted,10,15);
    n=prag_gw_push((int)n,&sorted,14,22);
    n=prag_gw_push((int)n,&sorted,40,44);
    n=prag_gw_push((int)n,&sorted,40,44);
    n=prag_gw_push((int)n,&sorted,99,99);
    n=prag_gw_merge((int)n,sorted);
    assert(n==2&&prag_gw_spans[0].lo==10&&prag_gw_spans[0].hi==30&&prag_gw_spans[1].lo==40&&prag_gw_spans[1].hi==44);
    // Independently compare union membership of randomized ranges, including gaps.
    uint32_t seed=123;
    for(int t=0;t<2048;t++){
        unsigned char oracle[256]={0};int ns=0;sorted=1;
        for(int k=0;k<64;k++){
            seed=seed*1664525u+1013904223u;unsigned lo=(seed>>16)%256;
            seed=seed*1664525u+1013904223u;unsigned hi=lo+((seed>>16)%(257-lo));
            memset(oracle+lo,1,hi-lo);ns=prag_gw_push(ns,&sorted,lo,hi);assert(ns>=0);
        }
        ns=prag_gw_merge(ns,sorted);
        for(unsigned i=0;i<256;i++){int got=0;for(int j=0;j<ns;j++)got|=prag_gw_spans[j].lo<=i&&i<prag_gw_spans[j].hi;assert(got==oracle[i]);}
    }
    for(unsigned i=0;i<256;i++)gww_put(0x10000ull*i+1,0x10000ull*i+999,2,1);
    assert(atomic_load(&g_ngww)==256 && !g_gw_all);
    gww_put(0x90000000,0x90010000,3,1);assert(g_gw_all==3);
    g_gw_all=0;gww_put(0x90000000,0x90010000,4,2);
    assert(!g_gw_all&&atomic_load(&g_ngww)==256&&g_gww[0].lo==0x90000000&&g_gww[0].fence==4);
    S.nattr=1;S.attr[0].fmt=1;S.stream[0].stride=4;
    nvn_refl rf={.nv=1};
    uint16_t ix[]={0,0xffff,2};
    p_draw_idx di={.ibuf=(uint64_t)(uintptr_t)ix,.itype=1,.count=3};
    S.restart.on=1;S.restart.index=0xffff;
    assert(vbuf_draw_bytes(0,&rf,NULL,&di)==12);
    di.base_vertex=-1;assert(vbuf_draw_bytes(0,&rf,NULL,&di)==UINT64_MAX);
    di.base_vertex=0;S.restart.on=0;assert(vbuf_draw_bytes(0,&rf,NULL,&di)==262144);
    gpu_written=1;assert(vbuf_draw_bytes(0,&rf,NULL,&di)==0&&prag_vbuf_unknown(NULL,&di));
    void *b=NULL;uint64_t o=0,g=0,m=0;
    assert(vbuf_pool_prefix(pool_hi-16,32,&b,&o,&g,&m)&&m==16&&g==pool_hi-16+0x100);
    assert(!vbuf_pool_prefix(pool_hi-16,16,&b,&o,&g,&m));
    assert(!vbuf_pool_prefix(pool_hi,32,&b,&o,&g,&m));
    assert(!vbuf_pool_prefix(pool_hi-15,32,&b,&o,&g,&m));
    resident=0;assert(!vbuf_pool_prefix(pool_hi-16,32,&b,&o,&g,&m));resident=1;
    pool_hi-=2;assert(vbuf_pool_prefix(pool_hi-14,32,&b,&o,&g,&m)&&m==12);
    assert(!prag_vbuf_unknown(NULL,NULL));
    p_draw dw={.first=0,.count=3};assert(!prag_vbuf_unknown(&dw,NULL));dw.ind=1;assert(prag_vbuf_unknown(&dw,NULL));
    free(prag_gw_spans);
    puts("[prag-dec23] 524288 interval-membership checks plus mapped pool, restart, overflow and slot-reuse cases PASS");
    return 0;
}
'''
def run(src):
    text=Path(src).read_text()
    def cut(a,b):
        i=text.index(a)
        return text[i:text.index(b,i)]
    code=HEAD+cut("enum { GWW_N = 256 };","// ---------- Submit-time uniform snapshots")+cut("typedef struct { uint64_t lo, hi; } prag_gw_span;","// The submission's GPU writes go into the page tables")+cut("static int vbuf_index_last(","static void prag_vbuf_note(")+MAIN
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"dec23.c"
        p.write_text(code)
        env=os.environ.copy()
        for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET","TVOS_DEPLOYMENT_TARGET","WATCHOS_DEPLOYMENT_TARGET","XROS_DEPLOYMENT_TARGET"):
            env.pop(k,None)
        cc=["cc","-fsanitize=undefined","-fno-sanitize-recover=all"]
        if sys.platform=="darwin":
            cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0","-fsanitize=undefined","-fsanitize-trap=undefined"]
        subprocess.run(cc+["-std=c11","-O2",str(p),"-o",str(p.with_suffix(""))],env=env,check=True)
        subprocess.run([str(p.with_suffix(""))],env=env,check=True,timeout=60)

if __name__=="__main__": run(sys.argv[1])
