// Virtual process PID agrees with pinned GetCurrentProcessId (1).
static void ssss_open_process(X86*c){
    uint32_t access=arg(c,0),pid=arg(c,2);
    if(pid!=1){set_last_error(87);set_eax(c,0);return;}
    if(access&~0x00101400u){set_last_error(5);set_eax(c,0);return;}
    uint32_t h=handle_new(H_PROCESS);handle_get(h,H_PROCESS)->process_access=access;set_eax(c,h);
}
static uint64_t ssss_power_gen=~uint64_t(0);
static std::map<uint32_t,uint32_t> ssss_power_state;
static void ssss_execution_state(X86*c){
    constexpr uint32_t continuous=0x80000000u;
    uint32_t flags=arg(c,0);
    if(!flags||(flags&~(continuous|3u))){set_last_error(87);set_eax(c,0);return;}
    uint64_t gen=mem_generation();
    if(gen!=ssss_power_gen){ssss_power_state.clear();ssss_power_gen=gen;}
    auto it=ssss_power_state.emplace(cur_thread_id(),continuous).first;
    uint32_t old=it->second;if(flags&continuous)it->second=flags;
    // Virtual guest state only: no disabling host thermal/power management.
    set_eax(c,old);
}
