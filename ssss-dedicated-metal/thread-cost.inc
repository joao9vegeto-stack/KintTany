// Measure elapsed time away from a guest thread, including the time another
// guest executes. Do not add these intervals across threads as CPU time.
struct SsssWaitCost {
    uint64_t epoch=0, blocked=0, yielded=0, max_wait=0;
    unsigned waits=0, yields=0, longest_handle=0;
    void record(unsigned tid, uint64_t from, bool handoff, unsigned handle){
        const uint64_t now=os_monotonic_ns();
        if(!epoch)epoch=from;
        uint64_t delta=now-from;
        if(handoff){yielded+=delta;++yields;}
        else{blocked+=delta;++waits;}
        if(delta>max_wait){max_wait=delta;longest_handle=handle;}
        if(now-epoch<2000000000ull)return;
        fprintf(stderr,"SSSS_THREAD_COST tid=%u mono_ns=%llu window_ms=%.1f block_ms=%.2f handoff_ms=%.2f waits=%u yields=%u longest_ms=%.2f handle=%08x\n",
            tid,(unsigned long long)now,(now-epoch)*1e-6,blocked*1e-6,yielded*1e-6,waits,yields,max_wait*1e-6,longest_handle);
        *this=SsssWaitCost{};epoch=now;
    }
};
static thread_local SsssWaitCost ssss_wait_cost;
