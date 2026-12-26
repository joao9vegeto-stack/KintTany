"""Port Build49 sparse-stream and visibility host changes to PIN.
Apply only exact, verified native anchors; new upstream full-texture
coverage remains authoritative. No old executable or old reflection.
"""
import json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def need(x,m):
    if not x:raise RuntimeError(m)
def patch(engine,report):
    root=engine/"dm/gfx/nvn";p=root/"nvn_mtl.m";g=root/"nvn_geometry.inc";h=root/"hle_nvn.c"
    m=p.read_text();geo=g.read_text();hs=h.read_text();done=[]
    def edit(a,b):
        nonlocal m
        need(m.count(a)==1,"Native anchor changed: "+a[:140]);m=m.replace(a,b,1)
    need("return vrange_covers(&g_vtex, p->lo, p->hi);" in m,"Upstream issue4035 fix absent")
    # An unmap retires pages, not the logical NVNbuffer declaration.
    a="        mtl_vbuf_drop_range(v->base + lo, hi - lo);"
    need(hs.count(a)==1 and hs.count("mtl_vbuf_drop_range(v->base, v->len);")==1,"Sparse unmap anchor")
    hs=hs.replace(a,"        extern void prag_restore_unmap(const void *, uint64_t);\n        prag_restore_unmap(v->base + lo, hi - lo);")
    a="void mtl_vbuf_drop_range(const void *mem, uint64_t size) {"
    edit(a,r'''static uint64_t p48_preserved, p48_mixed, p48_wakes;
void prag_restore_unmap(const void *mem, uint64_t size) {
    uintptr_t lo=(uintptr_t)mem;
    if (!lo || !size || size>UINTPTR_MAX-lo) return;
    os_unfair_lock_lock(&g_mu);
    if (vrange_overlaps(&g_vbuf,lo,lo+size)) ++p48_preserved;
    vtouch_drop_range_locked(lo,lo+size);
    os_unfair_lock_unlock(&g_mu);
}
'''+a)
    # Reuse the exact current host interval union under its actual lock.
    a="void mtl_pool_addressed(const void *mem, uint64_t size) {"
    i=m.index(a);j=m.index("void mtl_pool_unaddress(",i);block=m[i:j]
    b=block[block.index("    size_t i = addr_first(lo);"):block.index("    os_unfair_lock_unlock(&g_mu);")]
    edit(block,"static void p48_publish_locked(uintptr_t lo, uintptr_t hi) {\n"+b+"}\n"+block.replace(b,"    p48_publish_locked(lo,hi);\n"))
    done.append("logical NVNbuffer retention and addressed interval publication")
    # Restore the exact Build49 GPU report consumer with current os_unfair_lock
    # and the official full-coverage predicate. No GPU-derived pointer is
    # dereferenced on CPU or licensed without a current base mapping.
    fb=(ROOT/"mesh_feedback.inc").read_text()
    fb=fb.replace("!pthread_mutex_trylock(&g_mu)","os_unfair_lock_trylock(&g_mu)").replace("pthread_mutex_unlock(&g_mu)","os_unfair_lock_unlock(&g_mu)").replace("!p48_tex_only(e->lo,e->hi)","!pool_vtex_covers_locked(e)")
    fb=fb.replace("++mixed_assets;","{ ++mixed_assets; ++p48_mixed; }")
    need("pthread_mutex" not in fb and "p48_tex_only" not in fb,"Old lock or texture ABI")
    a="static void post_run(post_rec *r, uint64_t c0, uint64_t c1) {"
    edit(a,fb+"\n"+a)
    edit("POST_LOOP_HIT = 6 };","POST_LOOP_HIT = 6, POST_PRAG_RESTORE = 7 };")
    edit("else if (ops[i].kind == POST_LOOP_HIT)","else if (ops[i].kind == POST_PRAG_RESTORE) p48_complete((const uint32_t *)ops[i].val);\n        else if (ops[i].kind == POST_LOOP_HIT)")
    edit("g_post[i].kind == POST_LOOP_HIT) continue;","g_post[i].kind == POST_LOOP_HIT || g_post[i].kind == POST_PRAG_RESTORE) continue;")
    a="    if (cs->rf.loop_sites) enc_c_args(ce, loop_state(cs), DMSH_LOOP_SLOT);"
    comp=[k for k,x in report["kernels"].items() if x["status"]=="compiled" and x["probe12"] and x["stage"]=="cs"]
    cond=" || ".join('!strcmp(cs->key,"'+k+'_b")' for k in comp)
    need(set(["251426e9d44fd558","8c48c7ffd257c63d","5318516d206dba46"])<=set(comp),"Missing feedback shaders")
    edit(a,a+r'''
    if ('''+cond+r''') {
        int feedback = !strcmp(cs->key,"5318516d206dba46_b");
        const unsigned nr=4096u;
        size_t bytes=feedback ? (4160u+nr*8u)*sizeof(uint32_t) : 256u;
        id<MTLBuffer> pb=nil;
        arena_at at=arena_take(bytes,&pb);
        memset(at.cpu,0,bytes);
        uint32_t *words=(uint32_t *)at.cpu;
        if (feedback) {
            words[5]=(uint32_t)atomic_load(&g_cur_frame);
            words[63]=nr;
            post((post_op){.kind=POST_PRAG_RESTORE,.val=words});
        }
        enc_c_args(ce,at.gpu,12);
    }''')
    done.append("direct compute slot 12 and completed GPU LOD residency feedback")
    # Guard the actual backing Metal buffer, not just the declared guest span.
    edit("static inline int pc_holds(const pc_ent *c, uint64_t addr, uint64_t len) {",r'''static inline int pc_holds(const pc_ent *c, uint64_t addr, uint64_t len) {
    if (addr<c->base || addr<c->lo || addr>=c->hi || addr>=c->end) return 0;
    uint64_t offset=addr-c->base;
    if (offset>=c->blen) return 0;
    if (len!=MTL_LEN_UNKNOWN && len>c->blen-offset) return 0;''')
    a="if (has_buf) { *pc_lo = want_lo; *pc_hi = want_hi; *pc_reach = REACH_END; }"
    edit(a,"if (has_buf) { *pc_lo = MAX(want_lo,g_pools[bi].lo); *pc_hi = MIN(want_hi,g_pools[bi].hi); *pc_reach = REACH_END; }")
    a="    pc_ent c = {lo, hi, g_pools[i].base, g_pools[i].buf, g_pools[i].gpu, g_pools[i].blen, vgen, end, reach, g_pools[i].flags, (uint8_t)(whole_ord != 0)};"
    edit(a,r'''    const pool_ent *owner=&g_pools[i];
    if (!owner->blen || owner->blen>UINTPTR_MAX-owner->base) return;
    uintptr_t stop=MIN(owner->end,owner->base+owner->blen);
    lo=MAX(lo,MAX(owner->lo,owner->base));
    hi=MIN(hi,MIN(owner->hi,stop));
    end=MIN(end,stop);
    if (addr<lo || addr>=hi || addr>=end) return;
'''+a)
    done.append("bounded sparse Metal cache spans")
    # Bypass CPU snapshots when a physical range aliases GPU-written virtual
    # pages. Preserve current queue generation and all other fast paths.
    a="    ubq_slab *s = t->cur_slab;"
    edit(a,"    if (TARGET_OS_IPHONE && (copy_len>UINT64_MAX-addr || nvn_sparse_read_alias(addr,addr+copy_len))) return;\n"+a)
    a="    sbq_slab *s = t->cur_slab;"
    edit(a,"    if (TARGET_OS_IPHONE && (copy_len>UINT64_MAX-addr || nvn_sparse_read_alias(addr,addr+copy_len))) return;\n"+a)
    a="    if ((t->pflags & NVN_MEMORY_POOL_FLAGS_CPU_NO_ACCESS) || bytes > t->phi - addr || t->plo_sparse) return;"
    edit(a,a+"\n    if (TARGET_OS_IPHONE && (bytes>UINT64_MAX-addr || nvn_sparse_read_alias(addr,addr+bytes))) return;")
    a="if (need_len > s->len) return NULL;"
    edit(a,a+"\n            if (TARGET_OS_IPHONE && (s->copy_len>UINT64_MAX-addr || nvn_sparse_read_alias(addr,addr+s->copy_len))) return NULL;")
    a="if (size > s->len || size > s->copy_len) return NULL;"
    edit(a,a+"\n        if (TARGET_OS_IPHONE && (size>UINT64_MAX-addr || nvn_sparse_read_alias(addr,addr+size))) return NULL;")
    a="if (e->addr != c->src || e->len != (uint64_t)bytes) return 0;"
    edit(a,a+"\n    if (TARGET_OS_IPHONE && ((uint64_t)bytes>UINT64_MAX-e->addr || nvn_sparse_read_alias(e->addr,e->addr+bytes))) return 0;")
    a="nvn_sparse_alias(addr, addr + copy_len) || !nvn_host_readable(addr, copy_len)"
    edit(a,"(TARGET_OS_IPHONE ? nvn_sparse_read_alias(addr,addr+copy_len) : nvn_sparse_alias(addr,addr+copy_len)) || !nvn_host_readable(addr, copy_len)")
    done.append("physical/virtual alias snapshot guards")
    # Disabled forensic graphics slots remain explicitly bound. One zero
    # block per arena epoch; no per-draw trace allocations or stale address.
    a="static inline __attribute__((always_inline)) int encode_args("
    edit(a,r'''static uint64_t prag_restore_zero(void) {
    static uint64_t epoch, gpu;
    if (!gpu || epoch!=g_arena_epoch) {
        id<MTLBuffer> pb=nil;
        arena_at at=arena_take(256,&pb);
        memset(at.cpu,0,256);
        gpu=at.gpu; epoch=g_arena_epoch;
    }
    return gpu;
}
'''+a)
    def cond(stage,var):
        return " || ".join('!strcmp('+var+'->key,"'+k+'_b")' for k,x in report["kernels"].items() if x["status"]=="compiled" and x["probe12"] and x["stage"]==stage) or "0"
    # Bind after the existing argument path, so no cached path bypasses slot12.
    a="out:\n    AP_E(3);\n    return r;"
    edit(a,r'''out:
    if (r && en && (id)g_enc==en) {
        if (nvn_stage==1 && ('''+cond("ps","sh")+r'''))
            enc_r_args((id<MTL4RenderCommandEncoder>)en,MTLRenderStageFragment,prag_restore_zero(),12);
        if (nvn_stage==0 && metal_vertex && ('''+cond("vs","sh")+r'''))
            enc_r_vbuf((id<MTL4RenderCommandEncoder>)en,12,prag_restore_zero());
    }
    AP_E(3);
    return r;''')
    a='    if (g_mtk.ind) za_check(g_mtk.ind, "indirect mesh draw record", -1);'
    need(geo.count(a)==1,"Mesh encoder anchor")
    geo=geo.replace(a,"    if ("+cond("ms","ms")+") enc_r_vbuf(en,12,prag_restore_zero());\n"+a)
    done.append("probe slot bindings for compiled mesh/material/vertex cohort")
    # Every pipeline uses content SHA, and these libraries differ from both
    # previous generations. Give the new host its own user cache namespace.
    for old,new in [("pso_user-17dcc21b8f59.tsv","pso_user-17dcc21b8f59-restore1.tsv"),("pso_archive-17dcc21b8f59","pso_archive-17dcc21b8f59-restore1"),("pso_manifest-17dcc21b8f59.tsv.gz","pso_manifest-17dcc21b8f59-restore1.tsv.gz")]:
        edit(old,new)
    p.write_text(m);g.write_text(geo);h.write_text(hs)
    return done
