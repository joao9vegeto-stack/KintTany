// Replay thread only. A writable binding is a candidate, not proof of a store.
typedef struct { uint64_t lo,hi,src,sub,pass; uint32_t frame; char op[32]; } pv_write;
_Static_assert(24*sizeof(pv_write)<=2048,"capture bounds");
static _Thread_local pv_write pv_ring[4096];
static _Thread_local uint64_t pv_head;
static void pv_record(uint64_t lo,uint64_t n,uint64_t src,const char *op) {
    if (!lo || !n || n>UINT64_MAX-lo) return;
    pv_write *w=&pv_ring[pv_head++ & 4095];
    w->lo=lo; w->hi=lo+n; w->src=src; w->frame=(uint32_t)atomic_load(&g_cur_frame);
    w->pass=g_stat_pass; w->sub=g_sub_serial; strlcpy(w->op,op,32);
}
