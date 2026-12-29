
// The virtual GetSystemInfo currently exposes exactly one processor.
// The only valid ideal processor is therefore zero. MAXIMUM_PROCESSORS
// queries the current hint. Never change the native OS CPU affinity.
static void ssss_ideal_processor(X86*c){
    uint32_t h=arg(c,0),cpu=arg(c,1);
    if(h!=0xfffffffeu&&!handle_get(h,H_THREAD)){
        set_last_error(6);set_eax(c,UINT32_MAX);return;
    }
    if(cpu!=0&&cpu!=32){set_last_error(87);set_eax(c,UINT32_MAX);return;}
    set_eax(c,0);
}
