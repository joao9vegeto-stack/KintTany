// Direct entry for the few Win32/CRT leaves that dominate battle frames.
// Same handlers and order as the ordinary baton-holding path (scheduling
// checkpoint first, then the shim), without copying the CPU four times.
// Returns 0 with nothing changed when the ordinary path has to serve the call.
enum { SSSS_HOT_NONE=0,SSSS_HOT_ENTER,SSSS_HOT_LEAVE,SSSS_HOT_TID,SSSS_HOT_TLSGET,SSSS_HOT_TLSSET,
       SSSS_HOT_INC,SSSS_HOT_DEC,SSSS_HOT_COPY,SSSS_HOT_SET };
extern "C" int ssss_hot_import(unsigned kind,uint32_t sp,uint32_t*eax){
    if(!t_is_guest||t_free_run||sp<0x10000u||(sp&3u)||!gm_valid(sp,16))return 0;
    const uint32_t a0=rd32(sp+4);
    switch(kind){
    case SSSS_HOT_ENTER:
        if(!critsec::atomic_ok(a0))return 0;
        sched_checkpoint();
        // Contended: the ordinary shim blocks in the scheduler.
        if(!critsec::try_take(a0,t_id))return 0;
        *eax=0;return 1;
    case SSSS_HOT_LEAVE:
        if(!critsec::atomic_ok(a0)||critsec::owner(a0)!=t_id)return 0;
        sched_checkpoint();
        sched_leave_critsec(a0);
        *eax=0;return 1;
    case SSSS_HOT_TID:
        sched_checkpoint();*eax=t_id;return 1;
    case SSSS_HOT_TLSGET:
        sched_checkpoint();
        *eax=a0<TLS_SLOTS?rd32(cur_tls_base()+4*a0):0;return 1;
    case SSSS_HOT_TLSSET:
        sched_checkpoint();
        if(a0<TLS_SLOTS)wr32(cur_tls_base()+4*a0,rd32(sp+8));
        *eax=a0<TLS_SLOTS?1:0;return 1;
    case SSSS_HOT_INC:case SSSS_HOT_DEC:
        if(a0<0x10000u||(a0&3u)||!gm_valid(a0,4))return 0;
        sched_checkpoint();
        *eax=kind==SSSS_HOT_INC?recomp_lock_xadd32(a0,1u)+1u:recomp_lock_xadd32(a0,0xffffffffu)-1u;
        return 1;
    case SSSS_HOT_COPY:case SSSS_HOT_SET:{
        const uint32_t v=rd32(sp+8),n=rd32(sp+12);
        if(n&&(!a0||!gm_valid(a0,n)||(kind==SSSS_HOT_COPY&&(!v||!gm_valid(v,n)))))return 0;
        sched_checkpoint();
        if(n){
            if(kind==SSSS_HOT_COPY)memmove(gm_ptr(a0),gm_ptr(v),n);
            else memset(gm_ptr(a0),int(v),n);
        }
        *eax=a0;return 1;
    }
    default:return 0;
    }
}
