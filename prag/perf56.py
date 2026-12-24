"""Exact pending-write dependency acceleration and guest resolution negotiation."""
import json,os,platform,subprocess,sys,tempfile
from pathlib import Path
def apply(engine,once):
    items=json.loads(Path(__file__).with_name("perf56_hunks.json").read_text())
    for path,a,b in items:
        p=engine/path;p.write_text(once(p.read_text(),a,b))
    t=(engine/"dm/gfx/nvn/nvn_mtl.m").read_text()
    h=(engine/"dm/gfx/nvn/hle_nvn.c").read_text()
    def cut(s,a,b):
        i=s.index(a);return s[i:s.index(b,i)]
    src=cut(t,"typedef struct { int pct,slow,fast; } prag_drs_state;","static _Atomic int prag_drs_percent")
    src+=cut(h,"static int prag_input_dim(","NVN_NOPROTO(nvnDlssNetworkBuilderGetOptimalSettings")
    oracle=items[2][1].replace("static int pend_last(","static int reference(",1)
    new=items[2][2]
    # Exercise actual old and new search with the same bucket chains; use
    # 4 KiB ranges and no hash collisions in this synthetic single-level table.
    code=r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
enum{PEND_SPAN=8,PEND_HB=8192};
static uint64_t p56_pend_lo,p56_pend_hi,g_pend_lo[512],g_pend_hi[512];
static int g_pend_over,g_npend;
static uint32_t g_pend_lv=1,g_pend_gen=1,g_pend_hgen[PEND_HB];
static int g_pend_head[PEND_HB],nodes;
static struct {int e,next;} g_pend_node[4096];
static unsigned pend_shift(int lv){return 12+3*lv;}
static unsigned pend_bucket(uint64_t g,int lv){return (unsigned)((g+lv*23)&(PEND_HB-1));}
static int pend_chains(uint64_t a,uint64_t last){if(!g_pend_lv)return 1;unsigned s=pend_shift(__builtin_ctz(g_pend_lv));return (last>>s)-(a>>s)<PEND_SPAN;}
static void push(uint64_t a,uint64_t n){
    int e=g_npend++;g_pend_lo[e]=a;g_pend_hi[e]=a+n;
    if(!e||a<p56_pend_lo)p56_pend_lo=a;
    if(!e||a+n>p56_pend_hi)p56_pend_hi=a+n;
    for(uint64_t g=a>>12;g<=(a+n-1)>>12;g++){
        unsigned b=pend_bucket(g,0);assert(nodes<4096);
        g_pend_node[nodes].e=e;g_pend_node[nodes].next=g_pend_hgen[b]==g_pend_gen?g_pend_head[b]:-1;
        g_pend_hgen[b]=g_pend_gen;g_pend_head[b]=nodes++;
    }
}
'''+src+oracle+"\n"+new+r'''
static uint32_t r=123;
static uint32_t rnd(void){r=r*1664525u+1013904223u;return r;}
int main(void){
    prag_drs_state s={50,0,0};
    for(int i=0;i<24;i++)prag_drs_step(&s,10,33.33,0);
    assert(s.pct==75);
    for(int i=0;i<20;i++)prag_drs_step(&s,60,33.33,0);
    assert(s.pct==50);
    for(int i=0;i<4;i++)prag_drs_step(&s,10,33.33,0);
    assert(s.pct==55);
    for(int i=0;i<2;i++)prag_drs_step(&s,10,33.33,1);
    assert(s.pct==50);
    assert(prag_input_dim(1920,50)==960 && prag_input_dim(1080,50)==540);
    assert(prag_input_dim(1920,75)==1440 && prag_input_dim(1080,75)==810);
    assert(prag_input_dim(1920,67)==1280 && prag_input_dim(1080,67)==720);
    assert(prag_input_dim(1920,100)==1920 && prag_input_dim(1080,100)==1080);
    int w,h;
    prag_input_extent(1920,1080,480,&w,&h);assert(w==854&&h==480);
    prag_input_extent(1920,1080,720,&w,&h);assert(w==1280&&h==720);
    prag_input_extent(1920,1080,2160,&w,&h);assert(w==1920&&h==1080);
    prag_input_extent(3840,2160,480,&w,&h);assert(w==1280&&h==720);
    for(int t=0;t<64;t++){
        g_pend_gen++;g_npend=nodes=0;
        for(int i=0;i<256;i++)push(0x100000ull+rnd()%0x100000,1+rnd()%16000);
        for(int i=0;i<4096;i++){
            uint64_t a=0x80000ull+rnd()%0x200000,n=rnd()%0x50000;
            assert(pend_last(a,n)==reference(a,n));
        }
    }
    g_pend_over=1;assert(pend_last(1,1)==-2);g_pend_over=0;
    assert(pend_last(UINT64_MAX-2,4)==-2);
    puts("DRS controller and 262144 pending-write dependency queries PASS");
}
'''
    env=os.environ.copy()
    for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
    cc=["cc"]
    if sys.platform=="darwin":cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"perf.c";p.write_text(code)
        subprocess.run(cc+["-std=c11","-O2",str(p),"-o",str(p.with_suffix(""))],env=env,check=True)
        subprocess.run([str(p.with_suffix(""))],env=env,check=True,timeout=60)
