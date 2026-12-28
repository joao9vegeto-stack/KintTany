// VC10 startup state; included inside crt_startup.cpp's namespace.
static uint32_t ssss_app_type=0,ssss_matherr_callback=0;
static uint64_t ssss_startup_generation=~uint64_t(0);
static void ssss_reset_startup(){
    if(ssss_startup_generation!=mem_generation()){
        ssss_startup_generation=mem_generation();
        ssss_app_type=0;ssss_matherr_callback=0;
    }
}
static void ssss_set_app_type(X86*c){
    ssss_reset_startup();
    uint32_t type=arg(c,0);
    if(type>2){set_errno(c,EINVAL_);set_eax(c,0);return;}
    ssss_app_type=type;
    fprintf(stderr,"[crt10] app_type=%u (0=unknown,1=console,2=GUI)\n",type);
    set_eax(c,0);
}
static void ssss_get_app_type(X86*c){ssss_reset_startup();set_eax(c,ssss_app_type);}
static void ssss_set_matherr(X86*c){
    ssss_reset_startup();
    uint32_t fn=arg(c,0);
    if(fn&&!gm_valid(fn,1))fail("invalid matherr callback",fn);
    ssss_matherr_callback=fn;
    fprintf(stderr,"[crt10] matherr callback=%08x\n",fn);
    set_eax(c,0);
}
static void ssss_thread_locale(X86*c){
    // Kit implements one shared C/1252 locale. Query and disable are real;
    // separate per-thread locale tables are not implemented yet.
    int32_t mode=int32_t(arg(c,0));
    if(mode==0||mode==2){set_eax(c,2);return;}
    set_errno(c,EINVAL_);set_eax(c,UINT32_MAX);
}
static void ssss_is_mbblead(X86*c){
    // Only single-byte C/1252 codepages are accepted by this runtime.
    (void)arg(c,0);set_eax(c,0);
}
static void ssss_dllonexit(X86*c){
    uint32_t fn=arg(c,0),bp=arg(c,1),ep=arg(c,2);
    if(!fn||!gm_valid(fn,1)||!bp||!ep||bp==ep||!gm_valid(bp,4)||!gm_valid(ep,4)){
        set_errno(c,EINVAL_);set_eax(c,0);return;
    }
    uint32_t begin=rd32(bp),end=rd32(ep);
    if((begin==0)!=(end==0)||end<begin||((end-begin)&3)||
       (begin&&(!heap_owns(begin)||end-begin>heap_size(begin)))){
        set_errno(c,EINVAL_);set_eax(c,0);return;
    }
    uint32_t used=end-begin;
    if(used>0x1000000u-4){set_errno(c,ENOMEM_);set_eax(c,0);return;}
    uint32_t capacity=begin?heap_size(begin):0;
    if(capacity<used+4){
        uint32_t newsize=std::max(used+4,capacity?capacity*2:32u);
        if(newsize>0x1000000u)newsize=used+4;
        uint32_t newptr=begin?heap_realloc(begin,newsize):heap_alloc(newsize,true);
        if(!newptr){set_errno(c,ENOMEM_);set_eax(c,0);return;}
        begin=newptr;
    }
    wr32(begin+used,fn);wr32(bp,begin);wr32(ep,begin+used+4);
    set_eax(c,fn);
}
static void ssss_crt_debugger_hook(X86*c){
    // No Win32 debugger attached to this virtual process.
    fprintf(stderr,"[crt10] debugger notification reason=%u\n",arg(c,0));set_eax(c,0);
}
static void ssss_crt_watson(X86*c){(void)c;fail("VC10 invalid parameter: _invoke_watson");}
static void ssss_purecall(X86*c){(void)c;fail("VC10 pure virtual function called");}
