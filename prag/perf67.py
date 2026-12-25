"""Run 67: reduce serialized GPU work without dropping sparse or alias hazards.
Backport residency generations from upstream 5a83688536; pre-fragment
ordering inspired by 48c400bb79, conservatively guarded for this older ABI.
No shader ABI changes. A launcher switch restores the Run 66 host policy.
"""
from pathlib import Path
import subprocess, tempfile, os, sys, platform

HEADER=r'''
#ifndef PRAG67_H
#define PRAG67_H
#include <stdint.h>
static inline int p67_overlap(uint64_t lo,uint64_t hi,uint64_t x,uint64_t y) {
    return hi>lo && y>x && lo<y && x<hi;
}
static inline int p67_conflict(uint64_t lo,uint64_t hi,int write,
                              const uint64_t *wl,const uint64_t *wh,int nw,
                              const uint64_t *rl,const uint64_t *rh,int nr) {
    if(hi<=lo)return 1;
    for(int k=0;k<nw;k++)if(p67_overlap(lo,hi,wl[k],wh[k]))return 1;
    if(write)for(int k=0;k<nr;k++)if(p67_overlap(lo,hi,rl[k],rh[k]))return 1;
    return 0;
}
#endif
'''
def apply(engine,once):
    p=engine/"dm/gfx/nvn/nvn_mtl.m"
    s=p.read_text()
    def rep(a,b):
        nonlocal s
        s=once(s,a,b)
    (p.parent/"prag67.h").write_text(HEADER)
    a="static _Atomic uint64_t g_res_alloc_bytes;"
    rep(a,r'''#include "prag67.h"
// Queue generations from NxNative 5a83688536; done is published only after
// the commit, unwire and reference release, while the commit mutex is held.
static _Atomic uint64_t p67_res_want, p67_res_done, p67_res_fast;
static _Atomic int p67_mode=-1;
static int p67_on(void) {
    int m=atomic_load_explicit(&p67_mode,memory_order_acquire);
    if(m<0){ const char *v=getenv("DM_PRAG_PERF67");
        m=!v || strcmp(v,"0")!=0;
        atomic_store_explicit(&p67_mode,m,memory_order_release);
    }
    return m;
}
static uint64_t p67_compute_full,p67_compute_free,p67_render_guard,p67_render_end_full;
static int p67_pass_wrote,p67_render_ordered;
'''+a)
    a="    g_res_q[g_res_qn++] = (res_op){CFBridgingRetain(r), add};"
    rep(a,a+"\n    atomic_fetch_add_explicit(&p67_res_want,1,memory_order_release);")
    a="static void res_commit_retiring(NSArray<id<MTLAllocation>> *staging) { @autoreleasepool {"
    rep(a,a+r'''
    if(p67_on() && !staging){
        uint64_t w=atomic_load_explicit(&p67_res_want,memory_order_acquire);
        if(atomic_load_explicit(&p67_res_done,memory_order_acquire)==w){
            atomic_fetch_add_explicit(&p67_res_fast,1,memory_order_relaxed); return;
        }
    }''')
    a="    res_op *q = g_res_q; size_t n = g_res_qn; g_res_q = NULL; g_res_qn = g_res_qcap = 0;"
    rep(a,"    uint64_t p67_want=atomic_load_explicit(&p67_res_want,memory_order_relaxed);\n"+a)
    a="    free(q);\n    pthread_mutex_unlock(&g_res_commit_mu);\n    if (slow)"
    rep(a,"    free(q);\n    atomic_store_explicit(&p67_res_done,p67_want,memory_order_release);\n    pthread_mutex_unlock(&g_res_commit_mu);\n    if (slow)")
    # Compute: do not trust the old relaxed mode for unknown resources.
    # Existing game barriers, copy hazards and range limits stay in force.
    a='(e ? strcmp(e, "full") != 0 : !TARGET_OS_IPHONE);'
    rep(a,'(e ? strcmp(e, "full") != 0 : (!TARGET_OS_IPHONE || p67_on()));')
    a="    geo_access a = cs_access_of(cs, ind);\n    if (a.unknown && !dbar_unknown_game())"
    rep(a,r'''    geo_access a = cs_access_of(cs, ind);
    if(p67_on()){
        // Both virtual and physical sides of sparse aliases must be excluded.
        for(int i=0;i<a.n && !a.unknown;i++)
            if(a.r[i].hi<=a.r[i].lo || nvn_sparse_read_alias(a.r[i].lo,a.r[i].hi))a.unknown=1;
        if(a.unknown){ ++p67_compute_full; g_dbar_unknown++; g_dsp_game_bar=0; return dispatch_enc(); }
    }
    if (a.unknown && !dbar_unknown_game())''')
    a="    if (g_blit_ops && (g_dsp_game_bar || copy)) { if (g_dsp_game_bar) g_dbar_game++; else g_dbar_copy++; blit_barrier(); } else g_dbar_free++;"
    rep(a,r'''    if(p67_on()){
        // Explicit RAW, WAR and WAW protection even without a guest barrier.
        // Read/read overlap and genuinely disjoint ranges may overlap on GPU.
        for(int i=0;i<a.n && !copy;i++)
            copy=p67_conflict(a.r[i].lo,a.r[i].hi,a.r[i].write,
                              g_dw_lo,g_dw_hi,g_dw_n,g_dr_lo,g_dr_hi,g_dr_n);
        if(g_blit_ops && (g_dsp_game_bar || copy))++p67_compute_full;
        else ++p67_compute_free;
    }
'''+a)
    # Draw passes: use upstream's relaxed end only for passes with no unknown
    # buffer/image/global writes. Every potentially dependent pre-fragment
    # stage gets a full consumer barrier before its first draw.
    a='(TARGET_OS_IPHONE ? 0 : DM_GAME_DRAW_BARRIERS_GAME);'
    rep(a,'(TARGET_OS_IPHONE ? p67_on() : DM_GAME_DRAW_BARRIERS_GAME);')
    a="    int bg = barrier_game();"
    rep(a,a+"\n    p67_pass_wrote=0; p67_render_ordered=0;")
    a="[e barrierAfterQueueStages:MTLStageAll beforeStages:MTLStageFragment visibilityOptions:vis]; else g_ad_skipped++;"
    rep(a,"[e barrierAfterQueueStages:MTLStageAll beforeStages:(p67_on()?MTLStageAll:MTLStageFragment) visibilityOptions:vis]; else g_ad_skipped++;")
    a="g_bar_full++; ad_clear(); g_ad_relaxed = 0; g_ad_flushed = 1; }"
    rep(a,"g_bar_full++; ad_clear(); g_ad_relaxed = 0; g_ad_flushed = 1; p67_render_ordered=1; }")
    a="    if (!barrier_game()) { m4_end(e); return; }\n    gp_end(e);"
    rep(a,r'''    if (!barrier_game()) { m4_end(e); return; }
    if(p67_on() && (p67_pass_wrote || g_ad_all)){
        ++p67_render_end_full; m4_end(e); ad_clear(); return;
    }
    gp_end(e);''')
    a="static void ad_draw(NvProg *pr) {"
    rep(a,r'''// Unlike the newer upstream engine this ABI has no per-target pre-fragment
// directory. Conservatively guard ANY shader resource beyond plain host
// constants. Mesh/task/tess/geometry and unknown metadata always guard.
static int p67_prefrag_risky(NvShader *sh){
    if(!sh)return 0;
    for(int i=0;i<sh->rf.nb;i++){
        switch(sh->rf.b[i].kind){
        case NVN_RB_SUPPORT: case NVN_RB_C1: case NVN_RB_DRV0:
        case NVN_RB_DRV2: case NVN_RB_CBSIZE: case NVN_RB_TBIAS:
        case NVN_RB_SBLEN: break;
        default:return 1;
        }
    }
    return 0;
}
'''+a)
    a="    if (lw) { g_ad_all = 1; if (lw & 1) g_ad_imgw++;"
    rep(a,r'''    if(p67_on()){
        if(lw || S.tf_on) p67_pass_wrote=1;
        if(g_enc && g_ad_relaxed && !p67_render_ordered){
            int risk=lw || S.tf_on || ts || ms || lean || g_mtk.on ||
                     pr->sh[2] || pr->sh[3] || pr->sh[4] || p67_prefrag_risky(pr->sh[0]);
            if(risk){
                [g_enc barrierAfterQueueStages:MTLStageAll beforeStages:MTLStageAll visibilityOptions:resource_vis()];
                ++p67_render_guard; p67_render_ordered=1;
            }
        }
    }
'''+a)
    a='[g_enc barrierAfterQueueStages:MTLStageAll beforeStages:MTLStageFragment visibilityOptions:resource_vis()];\n            g_ad_flushed = 1;'
    rep(a,'[g_enc barrierAfterQueueStages:MTLStageAll beforeStages:(p67_on()?MTLStageAll:MTLStageFragment) visibilityOptions:resource_vis()];\n            if(p67_on())p67_render_ordered=1;\n            g_ad_flushed = 1;')
    # Fewer discretionary cuts, retain forced copies, GPU-idle and fence paths.
    a='getenv("DM_NVN_CUT"); v = e ? atoi(e) : 128;'
    rep(a,'getenv("DM_NVN_CUT"); v = e ? atoi(e) : (p67_on()?512:128);')
    a='getenv("DM_NVN_PASS_SPLIT"); v = e ? atoi(e) : 512;'
    rep(a,'getenv("DM_NVN_PASS_SPLIT"); v = e ? atoi(e) : (p67_on()?1024:512);')
    a="void mtl_barrier_stats(uint64_t *skip, uint64_t *full) { *skip = g_bar_skip; *full = g_bar_full;"
    rep(a,a+r'''
    MLOG("[prag67] optimized=%d compute_guarded=%llu compute_free=%llu render_consumer_guards=%llu render_full_ends=%llu empty_residency_skipped=%llu",
         p67_on(),(unsigned long long)p67_compute_full,(unsigned long long)p67_compute_free,
         (unsigned long long)p67_render_guard,(unsigned long long)p67_render_end_full,
         (unsigned long long)atomic_load_explicit(&p67_res_fast,memory_order_relaxed));''')
    p.write_text(s)
    # Portable differential checks execute the actual header used by native replay.
    with tempfile.TemporaryDirectory() as d:
        t=Path(d); c=t/"test.c"
        c.write_text(r'''
#include "prag67.h"
#include <assert.h>
#include <stdio.h>
int main(void){
    uint64_t wl[4]={10,100,0,0},wh[4]={20,120,0,0};
    uint64_t rl[4]={30,200,0,0},rh[4]={40,210,0,0};
    assert(!p67_conflict(20,30,1,wl,wh,2,rl,rh,2));
    assert(p67_conflict(19,21,0,wl,wh,2,rl,rh,2));
    assert(!p67_conflict(31,35,0,wl,wh,2,rl,rh,2));
    assert(p67_conflict(31,35,1,wl,wh,2,rl,rh,2));
    assert(p67_conflict(1,1,0,wl,wh,2,rl,rh,2));
    unsigned seed=7; unsigned cases=0;
    for(int trial=0;trial<8192;trial++){
        unsigned char writes[64]={0},reads[64]={0};
        for(int j=0;j<4;j++){
            seed=seed*1664525u+1013904223u; wl[j]=(seed>>16)%63;
            seed=seed*1664525u+1013904223u; wh[j]=wl[j]+1+(seed>>16)%(64-wl[j]);
            seed=seed*1664525u+1013904223u; rl[j]=(seed>>16)%63;
            seed=seed*1664525u+1013904223u; rh[j]=rl[j]+1+(seed>>16)%(64-rl[j]);
            for(uint64_t k=wl[j];k<wh[j];k++)writes[k]=1;
            for(uint64_t k=rl[j];k<rh[j];k++)reads[k]=1;
        }
        for(int j=0;j<32;j++){
            seed=seed*1664525u+1013904223u;unsigned lo=(seed>>16)%63;
            seed=seed*1664525u+1013904223u;unsigned hi=lo+1+(seed>>16)%(64-lo);
            int w=j&1,ref=0;
            for(unsigned k=lo;k<hi;k++)ref|=writes[k]||(w&&reads[k]);
            assert(p67_conflict(lo,hi,w,wl,wh,4,rl,rh,4)==ref);cases++;
        }
    }
    printf("[prag67] %u differential RAW/WAR/WAW range cases PASS\n",cases);
}
''')
        env=os.environ.copy()
        for k in ("SDKROOT","IPHONEOS_DEPLOYMENT_TARGET","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
        cc=["cc"] if sys.platform!="darwin" else ["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
        subprocess.run(cc+["-std=c11","-Wall","-Wextra","-Werror","-O2","-I",str(p.parent),str(c),"-o",str(t/"test")],check=True,env=env)
        subprocess.run([str(t/"test")],check=True,env=env)
    print("[prag67] native residency generation, guarded synchronization and cut policy applied",flush=True)
