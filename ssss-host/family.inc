// VC10 iostream state and locale object ABI, x86 (not host C++ layout).
// ios_base = 56 bytes, streambuf ptr +56, tie +60, fill +64.
// Actual guest virtual sync callback; no dummy success for an I/O error.
static std::mutex ssss_locale_ref_lock;
static uint64_t ssss_locale_id_gen=~uint64_t(0);
static uint32_t ssss_locale_next_id=0;
static uint32_t ssss_ios_self(X86*c){uint32_t p=c->r[R_ECX];range(p,72);return p;}
template<unsigned U> static void ssss_ios_fill_get(X86*c){
    uint32_t p=ssss_ios_self(c);set_eax(c,U==1?rd8(p+64):rd16(p+64));
}
template<unsigned O> static void ssss_ios_ptr_get(X86*c){
    uint32_t p=ssss_ios_self(c);set_eax(c,rd32(p+O));
}
static void ssss_ios_apply_state(uint32_t p,uint32_t bits,bool reraise){
    range(p,72);if(!bits)return;
    uint32_t state=(rd32(p+12)|bits|(rd32(p+56)?0:4))&0x17u;
    wr32(p+12,state);
    if(state&rd32(p+16)){
        fprintf(stderr,"[vc10-ios] exception mask=%08x state=%08x reraise=%d\n",rd32(p+16),state,int(reraise));
        // Never suppress an exception when the guest has enabled it.
        fail("VC10 ios failure requires native exception unwinding",p);
    }
}
static void ssss_ios_setstate(X86*c){
    ssss_ios_apply_state(ssss_ios_self(c),arg(c,0),arg(c,1)!=0);
}
static uint32_t ssss_ostream_base(uint32_t p){
    range(p,4);uint32_t vt=rd32(p);range(vt,8);
    int64_t base=int64_t(p)+int32_t(rd32(vt+4));
    if(base<0x10000||base>UINT32_MAX)fail("invalid VC10 virtual base",p);
    range(uint32_t(base),72);return uint32_t(base);
}
static void ssss_ostream_flush_impl(X86*c,uint32_t p,uint32_t base){
    uint32_t sb=rd32(base+56);
    if(sb&&rd32(base+12)==0){
        // VC10's pubsync virtual slot is byte offset 52 on x86.
        int32_t result=int32_t(ssss_stream_virtual(c,sb,13,nullptr,0));
        if(result==-1)ssss_ios_apply_state(base,4,false);
    }
    set_eax(c,p);
}
static void ssss_ostream_flush(X86*c){
    uint32_t p=c->r[R_ECX];ssss_ostream_flush_impl(c,p,ssss_ostream_base(p));
}
static void ssss_ostream_osfx(X86*c){
    uint32_t p=c->r[R_ECX],base=ssss_ostream_base(p);
    if(rd32(base+20)&2)ssss_ostream_flush_impl(c,p,base);
}
static void ssss_facet_incref_ptr(uint32_t p){
    range(p,8);uint32_t n=rd32(p+4);
    if(n==UINT32_MAX)fail("VC10 facet refcount overflow",p);
    wr32(p+4,n+1);
}
static void ssss_facet_incref(X86*c){
    std::lock_guard<std::mutex> lock(ssss_locale_ref_lock);
    ssss_facet_incref_ptr(c->r[R_ECX]);
}
static void ssss_facet_decref(X86*c){
    std::lock_guard<std::mutex> lock(ssss_locale_ref_lock);
    uint32_t p=c->r[R_ECX];range(p,8);uint32_t n=rd32(p+4);
    if(n)--n;
    wr32(p+4,n);set_eax(c,n?0:p);
}
static void ssss_locale_id(X86*c){
    std::lock_guard<std::mutex> lock(ssss_locale_ref_lock);
    uint64_t gen=mem_generation();
    if(gen!=ssss_locale_id_gen){ssss_locale_id_gen=gen;ssss_locale_next_id=0;}
    uint32_t p=c->r[R_ECX];range(p,4);uint32_t n=rd32(p);
    if(!n){
        if(ssss_locale_next_id==UINT32_MAX)fail("VC10 locale IDs exhausted");
        n=++ssss_locale_next_id;wr32(p,n);
    }else ssss_locale_next_id=std::max(ssss_locale_next_id,n);
    set_eax(c,n);
}
static void ssss_locale_id_init(uint32_t p){wr32(p,0);}
static void ssss_ios_getloc(X86*c){
    std::lock_guard<std::mutex> lock(ssss_locale_ref_lock);
    uint32_t p=c->r[R_ECX],ret=arg(c,0);range(p,56);range(ret,4);
    uint32_t loc=rd32(p+48);range(loc,4);uint32_t imp=rd32(loc);
    if(!imp)fail("VC10 ios missing locale implementation",p);
    ssss_facet_incref_ptr(imp);wr32(ret,imp);set_eax(c,ret);
}
static void ssss_register_family(){
    for(unsigned u:{1u,2u}){
        std::string t=u==1?"D":"_W",suffix="@"+t+"U?$char_traits@"+t+"@std@@@std@@";
        std::string cls="?$basic_ios"+suffix,os="?$basic_ostream"+suffix;
        ssss_stream_add("?fill@"+cls+"QBE"+t+"XZ",0,u==1?ssss_ios_fill_get<1>:ssss_ios_fill_get<2>);
        ssss_stream_add("?setstate@"+cls+"QAEXH_N@Z",2,ssss_ios_setstate);
        ssss_stream_add("?tie@"+cls+"QBEPAV?$basic_ostream@"+t+"U?$char_traits@"+t+"@std@@@2@XZ",0,ssss_ios_ptr_get<60>);
        ssss_stream_add("?rdbuf@"+cls+"QBEPAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@2@XZ",0,ssss_ios_ptr_get<56>);
        ssss_stream_add("?flush@"+os+"QAEAAV12@XZ",0,ssss_ostream_flush);
        ssss_stream_add("?_Osfx@"+os+"QAEXXZ",0,ssss_ostream_osfx);
    }
    ssss_stream_add("?_Incref@facet@locale@std@@QAEXXZ",0,ssss_facet_incref);
    ssss_stream_add("?_Decref@facet@locale@std@@QAEPAV123@XZ",0,ssss_facet_decref);
    ssss_stream_add("??Bid@locale@std@@QAEIXZ",0,ssss_locale_id);
    ssss_stream_add("?getloc@ios_base@std@@QBE?AVlocale@2@XZ",1,ssss_ios_getloc);
    imports_register_data_init("msvcp100.dll","?id@?$ctype@_W@std@@2V0locale@2@A",4,ssss_locale_id_init);
}
