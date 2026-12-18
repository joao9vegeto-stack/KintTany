// Consume the actual GPU descriptor reads after completion. A CPU-side probe
// of the pointer at c24[17]+0 sees only record zero. GPU results are hints
// about usage, never an authority on backing pages. Do not dereference them.
// Keep only intersections with currently mapped virtual segments. An unmap
// cuts g_vtouch, while Finalize releases the separate NVNbuffer declaration.
static void p48_complete(const uint32_t *p) {
    uint32_t requested=0, wake=0, absent=0, observed=0, mixed_assets=0, published=0;
    uint64_t kept=0,mixed=0,total=0;
    int locked=!pthread_mutex_trylock(&g_mu);
    unsigned printed=0;
    uint32_t examples[4][8];
    // Many instances share a model. Reuse only an exact match in this pass.
    struct p48_seen { uint64_t addr; uint32_t size,off; } seen[256]={0};
    for (unsigned j=0;j<p[63] && j<4096u;j++) {
        const uint32_t *r=p+64+4096+8*j;
        if (!r[0]) continue;
        observed++;
        if (p[0] && r[0]!=1 && printed<4) {
            unsigned k=0;
            while (k<printed && examples[k][0]!=r[0]) ++k;
            if (k==printed) memcpy(examples[printed++],r,8*sizeof(uint32_t));
        }
        if (!locked || r[0]==19 || r[0]==20) continue;
        uint64_t lo=r[2]|((uint64_t)r[3]<<32), n=r[4], off=r[7];
        if (!lo || (lo&3) || n<113u || n>(1ull<<30) || n>UINTPTR_MAX-lo || off>=n) continue;
        struct p48_seen *s=&seen[r[1]&255];
        if (s->addr==lo && s->size==n && s->off==off) continue;
        *s=(struct p48_seen){lo,(uint32_t)n,(uint32_t)off};
        requested++;
        uintptr_t at=lo+off;
        size_t t=vtouch_first(lo);
        if (t<g_nvtouch && g_vtouch[t].lo<=lo && g_vtouch[t].hi>=lo+n && addr_meets(at,at+1)) continue;
        int i=pool_held_base(at,1);
        if (i<0) { ++absent; continue; }
        if (!(g_pools[i].flags&NVN_MEMORY_POOL_FLAGS_VIRTUAL)) continue;
        uintptr_t end=lo+n;
        // Only acquire existing mappings. No fresh alias, stale GPU address
        // or copy of a previous frame survives a change of backing pages.
        pidx_sort();
        for (int k=pidx_first_base_overlap(lo);k<g_npool;++k) {
            pool_ent *e=&g_pools[g_pidx[k]];
            if (e->lo>=end) break;
            if (e->hi<=lo || e->reach==REACH_SPAN || !(e->flags&NVN_MEMORY_POOL_FLAGS_VIRTUAL)) continue;
            uintptr_t a=MAX(e->lo,lo), b=MIN(e->hi,end);
            if (!addr_meets(a,b)) { p48_publish_locked(a,b); ++published; }
            if (!e->n_other && !vrange_overlaps(&g_vbuf,e->lo,e->hi) &&
                !vtouch_overlaps(e->lo,e->hi) && vrange_overlaps(&g_vtex,e->lo,e->hi) &&
                !p48_tex_only(e->lo,e->hi)) ++mixed_assets;
            vtouch_add_locked(a,b);
            if (e->gmem_skip) { e->gmem_skip=0; ++wake; }
        }
    }
    if (locked) {
        if (wake) atomic_fetch_add(&g_pool_gen,1);
        p48_wakes+=wake; total=p48_wakes;
        kept=p48_preserved; mixed=p48_mixed;
        pthread_mutex_unlock(&g_mu);
    }
    if (!p[0] && !wake && !mixed_assets && !published) return;
    MLOG("[prag-stream48] F%u locked=%d seen=%u ranges=%u absent_now=%u wake=%u wakes=%llu preserved=%llu mixed_checks=%llu new_mixed_mesh=%u published=%u",
         p[5],locked,observed,requested,absent,wake,(unsigned long long)total,(unsigned long long)kept,(unsigned long long)mixed,mixed_assets,published);
    if (!p[0]) return;
    MLOG("[prag-reject48] F%u table=%u short=%u unmapped=%u zero=%u count=%u floor=%u mask=%u list_miss=%u list_empty=%u list_size=%u alternate=%u no_alt=%u partial=%u",
         p[5],p[19],p[20],p[21],p[22],p[23],p[24],p[25],p[26],p[27],p[29],p[30],p[31],p[32]);
    for(unsigned k=0;k<printed;k++){
        const uint32_t *r=examples[k];
        MLOG("[prag-model48] F%u reason=%u model=%u addr=%x%08x size=%u lod=%08x mask=%08x offset=%u",
            p[5],r[0],r[1],r[3],r[2],r[4],r[5],r[6],r[7]);
    }
}
