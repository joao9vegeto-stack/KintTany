"""Sparse geometry residency for the Prag2iOS host. Keep the guest ABI intact."""
from pathlib import Path

POLICY=r'''
// g_mu is held. A run in the address table is not a single resource. After
// vrun_set coalesces neighbours it may contain several textures, gaps and
// raw mesh buffers. Find the union, including entries crossing a cell edge.
// vrange_find_max returns only ranges containing x, with end strictly > x.
static uint64_t p48_mixed, p48_preserved, p48_wakes;
static int p48_tex_only(uintptr_t lo, uintptr_t hi) {
    if (hi <= lo || !vrange_overlaps(&g_vtex,lo,hi)) return 0;
    for (uintptr_t x=lo; x<hi;) {
        uintptr_t end=0;
        if (!vrange_find_max(&g_vtex,x,NULL,&end) || end<=x) {
            ++p48_mixed;
            return 0;
        }
        x=end;
    }
    return 1;
}
'''

UNMAP=r'''
// A MapVirtual hole retires *pages*, not the NVNbuffer. Keep the logical
// declaration through remaps. Access still requires a live vrun, and
// pool_find_ex_pc intersects the declaration with the contiguous mapping.
// Finalize, pool destruction and object reuse retain their original paths.
void prag48_unmap_pages(const void *,uint64_t);
void prag48_unmap_pages(const void *mem,uint64_t bytes) {
    uintptr_t lo=(uintptr_t)mem;
    if (!lo || !bytes || bytes>UINTPTR_MAX-lo) return;
    pthread_mutex_lock(&g_mu);
    if (vrange_overlaps(&g_vbuf,lo,lo+bytes)) ++p48_preserved;
    vtouch_drop_range_locked(lo,lo+bytes);
    pthread_mutex_unlock(&g_mu);
}
'''

def patch(root,m,once):
    h=root/'hle_nvn.c'
    s=h.read_text()
    a='    mtl_vbuf_drop_range(v->base + lo, hi - lo);'
    s=once(s,a,'''    extern void prag48_unmap_pages(const void *,uint64_t);
        prag48_unmap_pages(v->base + lo, hi - lo);''')
    if s.count('mtl_vbuf_drop_range(v->base, v->len);')!=1:
        raise RuntimeError('lost pool teardown')
    h.write_text(s)
    # Reuse the native interval union, including its generation bump, when
    # a GPU-generated pointer reaches a range no CPU getter has published.
    a='void mtl_pool_addressed(const void *mem, uint64_t size) {'
    left=m.index(a)
    right=m.index('void mtl_pool_unaddress(',left)
    block=m[left:right]
    content=block[block.index('    size_t i = addr_first(lo);'):block.index('    pthread_mutex_unlock')]
    helper='static void p48_publish_locked(uintptr_t lo,uintptr_t hi) {\n'+content+'}\n'
    m=once(m,block,helper+once(block,content,'    p48_publish_locked(lo,hi);\n'))
    # Use the same test in all four paths: building, eviction, deletion
    # of one texture and destruction of a texture pool.
    a='static size_t vtouch_first(uintptr_t lo) {'
    m=once(m,a,POLICY+a)
    a='void mtl_vbuf_drop_range(const void *mem, uint64_t size) {'
    m=once(m,a,UNMAP+a)
    a='vrange_overlaps(&g_vtex, p->lo, p->hi)'
    if m.count(a)!=2:raise RuntimeError('unexpected number of sparse texture gates')
    m=m.replace(a,'p48_tex_only(p->lo, p->hi)')
    m=once(m,'!vrange_overlaps(&g_vtex, g_pools[i].lo, g_pools[i].hi)',
           '!p48_tex_only(g_pools[i].lo, g_pools[i].hi)')
    a='if (!p->res || p->n_other || p->n_tex_reads) continue;'
    b=a+'\n                if (vrange_overlaps(&g_vbuf, p->lo, p->hi)'
    m=once(m,b,a+'\n                if (!p48_tex_only(p->lo,p->hi)) continue;\n                if (vrange_overlaps(&g_vbuf, p->lo, p->hi)')
    a='static void pv_complete(volatile uint32_t *data,uint32_t kind) {'
    return once(m,a,Path(__file__).with_name('mesh_feedback.inc').read_text()+'\n'+a)
