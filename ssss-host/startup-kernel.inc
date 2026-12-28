// SSSS startup compatibility: first real guest trace (build 11).
// Compiled inside the pinned kernel32 implementation, uses its actual handles.
static bool ssss_heap_terminate_on_corruption=false;
static uint64_t ssss_heap_policy_generation=0;
static void ssss_heap_set_information(X86*c){
    uint32_t h=arg(c,0),kind=arg(c,1),p=arg(c,2),n=arg(c,3);
    if(h && !handle_get(h,H_HEAP)){set_last_error(6);set_eax(c,0);return;}
    // HeapEnableTerminationOnCorruption = 1: process-wide and irreversible.
    // Metadata is host-side, not writable by guest heap overflows.
    if(kind==1){
        if(p||n){set_last_error(87);set_eax(c,0);return;}
        if(!heap_check().empty()){fprintf(stderr,"[heap] inconsistent metadata at policy enable\n");abort();}
        ssss_heap_policy_generation=mem_generation();
        ssss_heap_terminate_on_corruption=true;
        fprintf(stderr,"[heap] termination-on-corruption enabled for guest allocator\n");
        set_eax(c,1);return;
    }
    // We do not implement the Windows low-fragmentation heap or its
    // compatibility mode: return the documented failure, not fake success.
    set_last_error(50);set_eax(c,0);
}
static uint32_t ssss_pointer_cookie(){
    // Per guest arena, reversible obfuscation. Not a cryptographic primitive.
    static uint64_t generation=~uint64_t(0);
    static uint32_t cookie=0;
    if(generation!=mem_generation()){
        generation=mem_generation();
        uint64_t t=os_monotonic_ns()^(generation*0x9e3779b97f4a7c15ull);
        cookie=uint32_t(t^(t>>32))|1u;
    }
    return cookie;
}
static void ssss_encode_pointer(X86*c){set_eax(c,arg(c,0)^ssss_pointer_cookie());}
static void ssss_decode_pointer(X86*c){set_eax(c,arg(c,0)^ssss_pointer_cookie());}
static void ssss_processor_feature(X86*c){
    // Report only the conservative virtual x86 baseline, not host ARM features.
    // The compiler's optional SSE/AVX paths are not claimed before validation.
    const uint32_t f=arg(c,0);
    set_eax(c,f==1?1:0); // PF_FLOATING_POINT_EMULATED
}
static void ssss_init_critical_spin(X86*c){
    uint32_t p=arg(c,0);
    if(!p||!gm_valid(p,24)){set_last_error(87);set_eax(c,0);return;}
    memset(g_mem+p,0,24);wr32(p+4,0xffffffffu);
    // The virtual scheduler has a single runnable guest baton, so spin=0.
    wr32(p+20,0);set_eax(c,1);
}
static void ssss_set_current_directory_w(X86*c){
    uint32_t p=arg(c,0);
    if(!p||!gm_valid(p,2)){set_last_error(87);set_eax(c,0);return;}
    std::string want=gm_wstr(p);
    std::string host=win32_host_path(want);
    OsStat st{};
    if(host.empty()||os_stat(host.c_str(),&st)!=0||!st.is_dir){set_last_error(3);set_eax(c,0);return;}
    g_cur_dir=full_path_named(want);
    while(g_cur_dir.size()>3&&g_cur_dir.back()=='\\')g_cur_dir.pop_back();
    set_eax(c,1);
}
static void ssss_get_file_size_ex(X86*c){
    auto *o=handle_get(arg(c,0),H_FILE);uint32_t p=arg(c,1);
    if(!o){set_last_error(6);set_eax(c,0);return;}
    if(!p||!gm_valid(p,8)){set_last_error(87);set_eax(c,0);return;}
    OsStat st{};if(os_fd_stat(o->fd,&st)!=0){set_last_error(5);set_eax(c,0);return;}
    wr64(p,st.size);set_eax(c,1);
}
static void ssss_create_semaphore_w(X86*c){
    int32_t initial=int32_t(arg(c,1)),maximum=int32_t(arg(c,2));
    uint32_t p=arg(c,3);
    if(maximum<=0||initial<0||initial>maximum||(p&&!gm_valid(p,2))){set_last_error(87);set_eax(c,0);return;}
    const std::string name=p?gm_wstr(p):"";
    if(reuse_named_object(c,name,H_SEM))return;
    uint32_t h=handle_new(H_SEM);auto&o=handles()[h];
    o.count=initial;o.max_count=maximum;o.object_name=name;
    set_last_error(0);set_eax(c,h);
}
static void ssss_local_filetime(X86*c){
    // Same virtual UTC timezone as the existing FileTimeToLocalFileTime.
    uint32_t p=arg(c,0),q=arg(c,1);
    if(!p||!q||!gm_valid(p,8)||!gm_valid(q,8)){set_last_error(87);set_eax(c,0);return;}
    wr64(q,rd64(p));set_eax(c,1);
}
