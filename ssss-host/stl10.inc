// VC10 x86 STL container and lock primitives. No VC8 string-layout alias.
// ABI reference: Wine 11.0 dlls/msvcp90/misc.c, VC10 exports, and
// _Container_base0 semantics (iterator debugging disabled).
// This implementation uses the existing guest memory and Win32 scheduler.
static uint32_t ssss_this(X86*c,uint32_t size){
    uint32_t p=c->r[R_ECX];range(p,size);return p;
}
// Base0 is an empty base: orphan/swap cannot touch memory or track iterators.
static void ssss_base0_orphan(X86*c){(void)c;}
static void ssss_base0_swap(X86*c){(void)c;}
static void ssss_base12_ctor(X86*c){
    uint32_t p=ssss_this(c,4);wr32(p,0);set_eax(c,p);
}
static void ssss_base12_dtor(X86*c){
    // Proxy lifetime is owned by the derived container, not this base.
    (void)c;
}
static uint32_t ssss_proxy(uint32_t p){
    range(p,4);uint32_t proxy=rd32(p);
    if(proxy)range(proxy,8);
    return proxy;
}
static void ssss_base12_orphan(X86*c){
    uint32_t proxy=ssss_proxy(ssss_this(c,4));
    if(!proxy)return;
    // Proxy: container at +0, first iterator at +4. Iterator: proxy +0, next +4.
    // Validate the full chain first, bounded against cycles and corrupt links.
    std::vector<uint32_t> nodes;
    for(uint32_t p=rd32(proxy+4);p;){
        range(p,8);
        if(nodes.size()>=65536||rd32(p)!=proxy)fail("invalid VC10 iterator chain",p);
        nodes.push_back(p);p=rd32(p+4);
    }
    for(uint32_t p:nodes){wr32(p,0);wr32(p+4,0);}
    wr32(proxy+4,0);
}
static void ssss_base12_swap(X86*c){
    uint32_t a=ssss_this(c,4),b=arg(c,0);
    uint32_t x=ssss_proxy(a),y=ssss_proxy(b);
    if(a==b)return;
    if(x&&y&&x==y)fail("shared VC10 container proxy",x);
    wr32(a,y);wr32(b,x);
    if(y)wr32(y,a);
    if(x)wr32(x,b);
}
static uint64_t ssss_stl_gen=~uint64_t(0);
static std::array<uint32_t,8> ssss_stl_locks{};
static uint32_t ssss_stl_lock(X86*c,uint32_t id){
    if(id>=ssss_stl_locks.size())fail("invalid VC10 lock kind",id);
    if(ssss_stl_gen!=mem_generation()){
        ssss_stl_gen=mem_generation();ssss_stl_locks.fill(0);
    }
    uint32_t &h=ssss_stl_locks[id];
    if(!h){
        const uint32_t args[]={0,0,0};
        h=win32_call(c,"CreateMutexA",args,3);
        if(!h)fail("VC10 lock allocation failed");
    }
    return h;
}
static void ssss_lockit_ctor(X86*c){
    uint32_t p=ssss_this(c,4),id=arg(c,0),h=ssss_stl_lock(c,id);
    const uint32_t args[]={h,UINT32_MAX};
    uint32_t result=win32_call(c,"WaitForSingleObject",args,2);
    if(result!=0&&result!=0x80)fail("VC10 lock acquisition failed",id);
    wr32(p,id);set_eax(c,p);
}
static void ssss_lockit_dtor(X86*c){
    uint32_t p=ssss_this(c,4),id=rd32(p),h=ssss_stl_lock(c,id);
    if(!win32_call(c,"ReleaseMutex",&h,1))fail("VC10 lock release failed",id);
}
static void ssss_badoff_init(uint32_t p){wr64(p,UINT64_MAX);}
static void ssss_register_stl10(){
    const ImportShim entries[]={
      {"msvcp100.dll","?_Orphan_all@_Container_base0@std@@QAEXXZ",0,ssss_base0_orphan},
      {"msvcp100.dll","?_Swap_all@_Container_base0@std@@QAEXAAU12@@Z",1,ssss_base0_swap},
      {"msvcp100.dll","??0_Container_base12@std@@QAE@XZ",0,ssss_base12_ctor},
      {"msvcp100.dll","??1_Container_base12@std@@QAE@XZ",0,ssss_base12_dtor},
      {"msvcp100.dll","?_Orphan_all@_Container_base12@std@@QAEXXZ",0,ssss_base12_orphan},
      {"msvcp100.dll","?_Swap_all@_Container_base12@std@@QAEXAAU12@@Z",1,ssss_base12_swap},
      {"msvcp100.dll","??0_Lockit@std@@QAE@H@Z",1,ssss_lockit_ctor},
      {"msvcp100.dll","??1_Lockit@std@@QAE@XZ",0,ssss_lockit_dtor}
    };
    imports_register(entries,sizeof entries/sizeof entries[0]);
    imports_register_data_init("msvcp100.dll","?_BADOFF@std@@3_JB",8,ssss_badoff_init);
}
