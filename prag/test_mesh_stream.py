"""Host test of the patched sparse index + actual post-completion handler.
Only the backing hash map and Metal objects are substituted. No iOS APIs.
"""
from pathlib import Path
import os
import platform
import subprocess
import tempfile
import sys

HEAD=r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <stdatomic.h>
#include <string.h>
#include <assert.h>
#include <pthread.h>
#define MDIE(...) abort()
#define MLOG(...) printf(__VA_ARGS__)
#define MTL_LEN_UNKNOWN UINT64_MAX
#define NVN_MEMORY_POOL_FLAGS_VIRTUAL 0x200
#define MIN(a,b) ((a)<(b)?(a):(b))
#define MAX(a,b) ((a)>(b)?(a):(b))
static pthread_mutex_t g_mu=PTHREAD_MUTEX_INITIALIZER;
static _Atomic uint64_t g_pool_gen,g_vbuf_gen;
static int *g_pidx, g_pidx_cap, g_pidx_ok, g_plast=-1;
static void *realloc_or_die(void *p,size_t n,const char *why) {
    void *q=realloc(p,n); assert(q);return q;
}
typedef struct {size_t klen,n; uint64_t key[256]; void *v[256];} nvn_hmap;
static void *nvn_hm_get(nvn_hmap *t, const uint64_t *key){
    for(size_t j=0;j<t->n;j++)if(t->key[j]==*key)return t->v[j];
    return NULL;
}
static void nvn_hm_put(nvn_hmap *t,const uint64_t *key,void *v){
    size_t j=0;while(j<t->n && t->key[j]!=*key)j++;
    assert(j<256);if(j==t->n)++t->n;t->key[j]=*key;t->v[j]=v;
}
static void nvn_hm_del(nvn_hmap *t,const uint64_t *key){
    for(size_t j=0;j<t->n;j++)if(t->key[j]==*key){
        --t->n;t->key[j]=t->key[t->n];t->v[j]=t->v[t->n];return;
    }
    abort();
}
'''

MAIN=r'''
int main(void) {
    p65_cached_mode=0; // exact upstream path by default
    uint64_t a=0xdffff0000ull,z=a+0x30000;
    pool_ent cells[2]={{.lo=a,.hi=a+65536,.flags=0x200,.gmem_skip=1},
                       {.lo=a+131072,.hi=z,.flags=0x200,.gmem_skip=1}};
    g_npool=2;g_pools=cells;
    vrange_put(&g_vtex,1,NULL,a,a+4096);
    assert(vrange_overlaps(&g_vtex,a,z) && !p48_tex_only(a,z));
    vrange_put(&g_vtex,2,NULL,a+4097,z);
    assert(!p48_tex_only(a,z)); // even a one-byte gap counts
    vrange_put(&g_vtex,3,NULL,a+1024,a+8192);
    assert(p48_tex_only(a,z));
    vrange_del(&g_vtex,3,NULL,NULL);
    assert(vseg_clear_skip_locked(a+1024,a+8192,1) && !cells[0].gmem_skip);
    assert(cells[1].gmem_skip && !p48_tex_only(z,z));
    vrange_drop_pool(&g_vtex,NULL);
    // Exercise the index over the 4 GiB carry using an independent bitmap.
    uint32_t x=17;
    for(int trial=0;trial<4096;trial++){
        unsigned char set[48]={0};
        for(unsigned j=0;j<12;j++){
            x=x*1664525u+1013904223u;int l=(x>>16)%48;
            x=x*1664525u+1013904223u;int r=l+1+(x>>16)%(48-l);
            memset(set+l,1,r-l);
            vrange_put(&g_vtex,j+1,NULL,a+4096*l,a+4096*r);
        }
        for(int k=0;k<48;k++){
            int end=k+1+(int)((x+k)%(48-k));
            int full=memchr(set+k,0,end-k)==NULL;
            p65_cached_mode=0;
            assert(p48_tex_only(a+k*4096,a+end*4096)==full);
            p65_cached_mode=1;
            assert(p48_tex_only(a+k*4096,a+end*4096)==full);
            assert(p48_tex_only(a+k*4096,a+end*4096)==full);
            p65_cached_mode=0;
        }
        vrange_drop_pool(&g_vtex,NULL);
    }
    assert(p54_tex_hits>=196608);
    // Explicit cache invalidation after deleting and restoring the same range.
    p65_cached_mode=1;
    vrange_put(&g_vtex,91,NULL,a,z);
    assert(p48_tex_only(a,z) && p48_tex_only(a,z));
    vrange_del(&g_vtex,91,NULL,NULL);
    assert(!p48_tex_only(a,z));
    vrange_put(&g_vtex,91,NULL,a,z);
    assert(p48_tex_only(a,z));
    vrange_drop_pool(&g_vtex,NULL);
    p65_cached_mode=0;
    // Reproduce the old loss, then use the new page path.
    vrange_put(&g_vbuf,37,NULL,a,z);
    assert(vrange_drop_range(&g_vbuf,a+65536,a+131072));
    assert(!vrange_overlaps(&g_vbuf,a,a+16));
    vrange_put(&g_vbuf,37,NULL,a,z);
    vtouch_add_locked(a,z);
    prag48_unmap_pages((void *)(a+65536),65536);
    assert(vrange_overlaps(&g_vbuf,a,a+16) && p48_preserved==1);
    assert(!vtouch_overlaps(a+65536,a+131072) && pool_held_base(a+65536,1)<0);
    assert(vtouch_overlaps(a,a+16) && vtouch_overlaps(z-16,z));
    mtl_vbuf_drop_range((void*)a,z-a);
    assert(!g_vbuf.n && !g_nvtouch);
    // Dynamic GPU table (not entry zero), no trace. A missing page must
    // never be invented. A blocked callback is nonblocking and can retry.
    cells[0].gmem_skip=1;
    uint32_t p[4160+24]={0};p[63]=3;
    uint32_t *r=p+4160;r[0]=26;r[1]=285;r[2]=(uint32_t)a;r[3]=a>>32;
    r[4]=z-a;r[7]=131072;
    memcpy(r+8,r,32);memcpy(r+16,r,32);r[16]=19;
    pthread_mutex_lock(&g_mu);p48_complete(p);pthread_mutex_unlock(&g_mu);
    assert(!p48_wakes);
    p48_complete(p);
    assert(addr_meets(a,a+4) && !addr_meets(a+65536,a+131072) && addr_meets(z-4,z));
    assert(p48_wakes==2 && !cells[0].gmem_skip && !cells[1].gmem_skip);
    assert(!vtouch_overlaps(a+65536,a+131072));
    p48_complete(p);assert(p48_wakes==2);
    printf("\nmesh stream: lost declaration reproduced, remap, GPU feedback and 196608 differential upstream/cache coverage cases passed\n");
}
'''

def run(src):
    s=Path(src).read_text()
    def cut(a,b):
        i=s.index(a)
        return s[i:s.index(b,i)]
    code=HEAD+cut('enum { REACH_WHOLE','static pool_ent *g_pools')+'''
static pool_ent *g_pools;static int g_npool;
'''+cut('static struct { uintptr_t lo, hi; } *g_addr;', 'void mtl_pool_unaddress(')+cut('enum { VRANGE_SHIFT','static void pool_gone_release(')+cut(
        'void prag48_unmap_pages(const void *,uint64_t);','void mtl_vtex_drop_pool(')+cut(
        'static int pool_held_impl(','// Walk contiguous base sparse')+cut(
        'static void p48_complete(', 'static void pv_complete(volatile uint32_t *data')+MAIN
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'sparse.c'
        p.write_text(code.replace('__unsafe_unretained id<MTLBuffer>','void *'))
        # The packaging runner exports IPHONEOS_DEPLOYMENT_TARGET=26.0.
        # This executable runs on the host. Never pass the iOS target or
        # SDK into its compile/link, or mutate the subsequent app's env.
        env=os.environ.copy()
        for k in ('IPHONEOS_DEPLOYMENT_TARGET','SDKROOT','MACOSX_DEPLOYMENT_TARGET',
                  'TVOS_DEPLOYMENT_TARGET','WATCHOS_DEPLOYMENT_TARGET','XROS_DEPLOYMENT_TARGET'):
            env.pop(k,None)
        cc=['cc','-fsanitize=undefined','-fno-sanitize-recover=all']
        if sys.platform=='darwin':
            cc=['xcrun','--sdk','macosx','clang','-target',platform.machine()+'-apple-macos14.0',
                '-fsanitize=undefined','-fsanitize-trap=undefined']
        subprocess.run(cc+['-std=c11','-O2','-pthread',str(p),'-o',str(p.with_suffix(''))],
                       env=env,check=True)
        subprocess.run([str(p.with_suffix(''))],env=env,check=True,timeout=60)

if __name__=='__main__': run(sys.argv[1])
