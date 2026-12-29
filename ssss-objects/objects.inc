// VC10 x86 object lifetimes for classic local streams. No platform provider.
// Object offsets independently checked with Clang i686-pc-windows-msvc:
// ios_base 56, basic_ios 72, ostream virtual base +8, istream +16,
// iostream ostream subobject +16, virtual base +24. The final hidden
// constructor parameter controls construction of virtual bases.
enum SsssIoKind { IoBase, IoOut, IoIn, IoBoth, IoBuf };
static const char* ssss_io_kind_name(SsssIoKind k){
    switch(k){case IoBase:return "basic_ios";case IoOut:return "basic_ostream";
    case IoIn:return "basic_istream";case IoBoth:return "basic_iostream";case IoBuf:return "basic_streambuf";}
    fail("invalid VC10 stream kind");return "";
}
static std::string ssss_io_name(unsigned u,SsssIoKind k){
    std::string t=u==1?"D":"_W";
    return "?$"+std::string(ssss_io_kind_name(k))+"@"+t+"U?$char_traits@"+t+"@std@@@std@@";
}
static uint32_t ssss_io_offset(SsssIoKind k){return k==IoOut?8:k==IoIn?16:k==IoBoth?24:0;}
static uint32_t ssss_io_typeinfo(const std::string&name){
    uint32_t p=heap_alloc(uint32_t(8+name.size()+1),true);
    if(!p)fail("VC10 stream RTTI allocation");
    wr32(p,imports_alloc_data("msvcr80.dll","??_7type_info@@6B@"));
    memcpy(gm_ptr(p+8),name.c_str(),name.size()+1);return p;
}
struct SsssBaseDesc{std::string name;uint32_t descendants;int32_t offset,pdisp,vdisp;uint32_t attributes;};
// Store genuine 32-bit complete-object locator and base descriptors. Dynamic
// cast/unwind remain separate; these descriptors aren't host RTTI objects.
static void ssss_io_rtti(uint32_t vt,uint32_t off,uint32_t flags,const std::vector<SsssBaseDesc>& bases){
    if(bases.empty()||bases.size()>16)fail("invalid stream RTTI hierarchy");
    uint32_t block=heap_alloc(uint32_t(36+bases.size()*32),true);
    if(!block)fail("VC10 stream RTTI allocation");
    uint32_t ch=block+20,ar=block+36,desc=ar+uint32_t(bases.size()*4);
    wr32(block+4,off);wr32(block+16,ch);wr32(ch+4,flags);wr32(ch+8,uint32_t(bases.size()));wr32(ch+12,ar);
    for(unsigned i=0;i<bases.size();++i){
        const auto&v=bases[i];uint32_t d=desc+i*28,t=ssss_io_typeinfo(v.name);
        if(!i)wr32(block+12,t);
        wr32(ar+i*4,d);wr32(d,t);wr32(d+4,v.descendants);wr32(d+8,uint32_t(v.offset));
        wr32(d+12,uint32_t(v.pdisp));wr32(d+16,uint32_t(v.vdisp));wr32(d+20,v.attributes);
    }
    wr32(vt-4,block);
}
static uint32_t ssss_obj_tramp(const std::string&name,void(*fn)(X86*),uint8_t n){
    uint32_t p=imports_alloc_trampoline("msvcp100.dll",name.c_str(),fn,n);
    if(!p)fail("VC10 object trampoline allocation");return p;
}
static uint32_t ssss_obj_alloc(uint32_t n){uint32_t p=heap_alloc(n,true);if(!p)fail("VC10 object allocation");return p;}
static uint32_t ssss_obj_vtable(unsigned u,SsssIoKind k){
    std::string n="??_7"+ssss_io_name(u,k)+"6B@";
    uint32_t p=imports_alloc_data("msvcp100.dll",n.c_str());if(!p)fail("VC10 object vtable absent");return p;
}
static void ssss_owned_free(uint32_t p){if(!p)return;if(!heap_owns(p))fail("VC10 invalid object ownership",p);heap_free(p);}
// Classic locale: a persistent _Locimp reference held by the runtime, with
// an owned C name and exact VC10 _Yarn_char (pointer + inline null) layout.
// The facet list initially empty; Getcat constructs the classic facet on demand.
static void ssss_classic_loc_delete(X86*c){
    // The single process-wide classic locale holds an owning reference.
    // Deleting that reference is an invalid operation.
    fail("cannot delete process classic locale",c->r[R_ECX]);
}
static void ssss_classic_loc_init(uint32_t p){
    uint32_t vt=ssss_obj_alloc(8),name=ssss_obj_alloc(2);
    wr32(vt+4,ssss_obj_tramp("__ssss_classic_loc_delete",ssss_classic_loc_delete,1));
    ssss_io_rtti(vt+4,0,0,{{".?AV_Locimp@locale@std@@",1,0,-1,0,0},{".?AVfacet@locale@std@@",0,0,-1,0,0}});
    wr32(p,vt+4);wr32(p+4,1);wr32(p+16,0x3f);wr8(name,'C');wr32(p+24,name);
}
static uint32_t ssss_classic_loc(){
    uint32_t p=imports_alloc_data("msvcp100.dll","__ssss_classic_locimp");
    if(!p)fail("VC10 classic locale unavailable");return p;
}
static void ssss_global_locale(X86*c){set_eax(c,ssss_classic_loc());}
static uint32_t ssss_loc_new(){
    uint32_t loc=ssss_obj_alloc(4),imp=ssss_classic_loc();
    {std::lock_guard<std::mutex> g(ssss_locale_ref_lock);ssss_facet_incref_ptr(imp);}
    wr32(loc,imp);return loc;
}
static void ssss_loc_release(X86*c,uint32_t loc){
    if(!loc)return;
    range(loc,4);uint32_t imp=rd32(loc);if(imp){
        range(imp,8);bool dispose=false;
        {std::lock_guard<std::mutex> g(ssss_locale_ref_lock);
         uint32_t n=rd32(imp+4);
         if(!n||(imp==ssss_classic_loc()&&n==1))fail("VC10 locale reference underflow",imp);
         wr32(imp+4,n-1);dispose=n==1;}
        if(dispose){uint32_t flags=1;ssss_stream_virtual(c,imp,0,&flags,1);}
    }
    ssss_owned_free(loc);
}
template<unsigned U> static void ssss_sb_ctor(X86*c){
    uint32_t p=c->r[R_ECX];range(p,60);
    uint32_t loc=ssss_loc_new(),cs=ssss_obj_alloc(24);
    win32_call(c,"InitializeCriticalSection",&cs,1);
    memset(gm_ptr(p),0,60);wr32(p,ssss_obj_vtable(U,IoBuf));wr32(p+4,cs);
    for(unsigned i=0;i<2;++i){wr32(p+16+i*4,p+8+i*4);wr32(p+32+i*4,p+24+i*4);wr32(p+48+i*4,p+40+i*4);}
    wr32(p+56,loc);set_eax(c,p);
}
template<unsigned U> static void ssss_sb_destroy(X86*c,uint32_t p){
    range(p,60);uint32_t cs=rd32(p+4),loc=rd32(p+56);
    if(cs){range(cs,24);win32_call(c,"DeleteCriticalSection",&cs,1);ssss_owned_free(cs);wr32(p+4,0);}
    if(loc){ssss_loc_release(c,loc);wr32(p+56,0);}
    wr32(p,ssss_obj_vtable(U,IoBuf));
}
template<unsigned U> static void ssss_sb_dtor(X86*c){ssss_sb_destroy<U>(c,c->r[R_ECX]);}
template<unsigned U> static void ssss_sb_delete(X86*c){
    uint32_t p=c->r[R_ECX],flags=arg(c,0);
    if(flags&~3u)fail("invalid streambuf deletion flags",p);
    if(flags&2){range(p-4,4);uint32_t n=rd32(p-4);
        if(n>65536||!heap_owns(p-4)||uint64_t(n)*60+4>heap_size(p-4))fail("invalid streambuf array",p);
        while(n)ssss_sb_destroy<U>(c,p+60*(--n));ssss_owned_free(p-4);
    }else{ssss_sb_destroy<U>(c,p);if(flags&1)ssss_owned_free(p);}
    set_eax(c,p);
}
template<unsigned U> static void ssss_sb_eof(X86*c){set_eax(c,ssss_stream_eof<U>());}
static void ssss_sb_seek_fail(X86*c){
    uint32_t p=arg(c,0);range(p,24);memset(gm_ptr(p),0,24);wr64(p,UINT64_MAX);set_eax(c,p);
}
template<unsigned U> static void ssss_sb_vt(uint32_t vt){
    ssss_io_rtti(vt,0,0,{{".?AV"+ssss_io_name(U,IoBuf),0,0,-1,0,0}});
    struct M{const char* name;void(*fn)(X86*);uint8_t n;};
    const M table[]={
        {"delete",ssss_sb_delete<U>,1},{"lock",ssss_stream_mutex<true>,0},{"unlock",ssss_stream_mutex<false>,0},
        {"overflow",ssss_sb_eof<U>,1},{"pbackfail",ssss_sb_eof<U>,1},{"showmanyc",ssss_stream_showmany,0},
        {"underflow",ssss_sb_eof<U>,0},{"uflow",ssss_stream_uflow<U>,0},{"xsgetn",ssss_stream_xsn<U,false>,3},
        {"xsputn",ssss_stream_xsn<U,true>,3},{"seekoff",ssss_sb_seek_fail,5},{"seekpos",ssss_sb_seek_fail,8},
        {"setbuf",ssss_stream_setbuf,3},{"sync",ssss_stream_sync,0},{"imbue",ssss_stream_imbue,1}};
    for(unsigned i=0;i<15;++i)wr32(vt+4*i,ssss_obj_tramp("__ssss_sb"+std::to_string(U)+"_"+table[i].name,table[i].fn,table[i].n));
}
template<unsigned U> static void ssss_ios_ctor_at(uint32_t p){
    range(p,72);memset(gm_ptr(p),0,72);wr32(p,ssss_obj_vtable(U,IoBase));
}
template<unsigned U> static void ssss_ios_ctor_full(X86*c){uint32_t p=c->r[R_ECX];ssss_ios_ctor_at<U>(p);set_eax(c,p);}
template<unsigned U> static void ssss_ios_init_at(uint32_t p,uint32_t sb,bool standard){
    range(p,72);if(standard)fail("VC10 standard stream global registration not supported",p);
    if(sb)range(sb,60);
    wr32(p+8,0);wr32(p+12,sb?0:4);wr32(p+16,0);wr32(p+20,0x201);
    wr64(p+24,6);wr64(p+32,0);wr32(p+40,0);wr32(p+44,0);
    wr32(p+48,ssss_loc_new());wr32(p+56,sb);wr32(p+60,0);wr16(p+64,' ');
}
template<unsigned U> static void ssss_ios_destroy(X86*c,uint32_t p){
    range(p,72);uint32_t loc=rd32(p+48);
    if(rd32(p+8))fail("VC10 registered standard stream destruction unsupported",p);
    // Snapshot callback and iword/pword nodes before freeing, reject cycles.
    std::vector<uint32_t> cb,arr;
    auto collect=[&](uint32_t n,std::vector<uint32_t>&list,uint32_t bytes){
        while(n){range(n,bytes);if(list.size()>=4096||!heap_owns(n)||heap_size(n)<bytes||
            std::find(list.begin(),list.end(),n)!=list.end())fail("invalid ios node list",n);
            list.push_back(n);n=rd32(n);}
    };
    collect(rd32(p+44),cb,12);collect(rd32(p+40),arr,16);
    for(auto n:cb){uint32_t a[]={0,p,rd32(n+4)},fn=rd32(n+8);if(fn)guest_call(c,fn,a,3);}
    wr32(p+44,0);wr32(p+40,0);
    for(auto n:cb)ssss_owned_free(n);
    for(auto n:arr)ssss_owned_free(n);
    if(loc){ssss_loc_release(c,loc);wr32(p+48,0);}
    wr32(p,ssss_obj_vtable(U,IoBase));
}
template<unsigned U> static void ssss_ios_dtor_full(X86*c){ssss_ios_destroy<U>(c,c->r[R_ECX]);}
// Non-deleting destructors of ostream/istream/iostream do not destroy
// their virtual basic_ios base. The deleting/vbase destructor does.
template<unsigned U,SsssIoKind K> static void ssss_io_nondelete(X86*c){
    uint32_t base=c->r[R_ECX];range(base,72);
    // During base destruction the correct base-class vtable is installed.
    // No owned resource belongs to the nonvirtual stream subobject.
    if constexpr(K==IoBoth)wr32(base,ssss_obj_vtable(U,IoIn));
    else wr32(base,ssss_obj_vtable(U,K));
}
template<unsigned U,SsssIoKind K> static void ssss_io_delete(X86*c){
    uint32_t base=c->r[R_ECX],off=ssss_io_offset(K),flags=arg(c,0);
    if(base<off+0x10000u||flags&~3u)fail("invalid stream deletion",base);
    uint32_t p=base-off,stride=off+72;
    if(flags&2){range(p-4,4);uint32_t n=rd32(p-4);
        if(n>65536||!heap_owns(p-4)||uint64_t(n)*stride+4>heap_size(p-4))fail("invalid stream array",p);
        while(n)ssss_ios_destroy<U>(c,p+stride*(--n)+off);ssss_owned_free(p-4);
    }else{ssss_ios_destroy<U>(c,base);if(flags&1)ssss_owned_free(p);}
    set_eax(c,p);
}
template<unsigned U,SsssIoKind K> static void ssss_io_vt(uint32_t vt){
    auto name=[&](SsssIoKind k){return ".?AV"+ssss_io_name(U,k);};
    std::vector<SsssBaseDesc> bases;
    auto ios=[&](int32_t pdisp,int32_t vdisp){
        bases.push_back({name(IoBase),2,0,pdisp,vdisp,pdisp<0?0u:0x10u});
        bases.push_back({".?AVios_base@std@@",1,0,pdisp,vdisp,pdisp<0?0u:0x10u});
        bases.push_back({".?AV?$_Iosb@H@std@@",0,0,pdisp,vdisp,pdisp<0?0u:0x10u});
    };
    if constexpr(K==IoBase){ios(-1,0);}
    else if constexpr(K==IoBoth){
        bases.push_back({name(K),8,0,-1,0,0});
        bases.push_back({name(IoIn),3,0,-1,0,0});ios(0,4);
        bases.push_back({name(IoOut),3,16,-1,0,0});ios(16,4);
    }else{bases.push_back({name(K),3,0,-1,0,0});ios(0,4);}
    ssss_io_rtti(vt,ssss_io_offset(K),K==IoBoth?3:K==IoBase?0:2,bases);
    wr32(vt,ssss_obj_tramp("__ssss_io_delete_"+std::to_string(U)+"_"+std::to_string(K),ssss_io_delete<U,K>,1));
}
template<unsigned Off> static void ssss_vb_init(uint32_t p){wr32(p,0);wr32(p+4,Off);}
static uint32_t ssss_vb(const char*n){uint32_t p=imports_alloc_data("msvcp100.dll",n);if(!p)fail("missing VC10 vbtable");return p;}
template<unsigned U,SsssIoKind K> static void ssss_io_ctor(X86*c){
    uint32_t p=c->r[R_ECX],sb=arg(c,0);range(p,K==IoBoth?20:4);
    bool standard=K==IoOut&&arg(c,1),virt=arg(c,K==IoOut?2:1)!=0;
    if(standard)fail("standard stream constructor not implemented",p);
    if(virt){
        wr32(p,ssss_vb(K==IoBoth?"__ssss_vb24":"__ssss_vb8"));
        if constexpr(K==IoBoth)wr32(p+16,ssss_vb("__ssss_vb8"));
    }
    uint32_t base=ssss_ostream_base(p);
    if(virt)ssss_ios_ctor_at<U>(base);
    if constexpr(K==IoBoth){
        if(ssss_ostream_base(p+16)!=base)fail("inconsistent iostream virtual base",p);
        wr64(p+8,0);
    }
    ssss_ios_init_at<U>(base,sb,standard);
    wr32(base,ssss_obj_vtable(U,K));set_eax(c,p);
}
// C locale wide ctype facet. All virtual slots perform the documented
// classic C-locale operations, not host pointer casts. Named locales other
// than C are deliberately rejected by Getcat.
static uint16_t ssss_classic_mask(uint16_t ch){
    uint16_t m=0;
    if(ch>='A'&&ch<='Z')m|=0x101;
    if(ch>='a'&&ch<='z')m|=0x102;
    if(ch>='0'&&ch<='9')m|=4;
    if(ch==' '||(ch>=9&&ch<=13))m|=8;
    if(ch<32||ch==127)m|=0x20;
    if(ch==' '||ch=='\t')m|=0x40;
    if((ch>='0'&&ch<='9')||(ch>='A'&&ch<='F')||(ch>='a'&&ch<='f'))m|=0x80;
    if(ch>=33&&ch<=126&&!(m&0x107))m|=0x10;
    return m;
}
static void ssss_ctype_delete(X86*c){
    uint32_t p=c->r[R_ECX],flags=arg(c,0);range(p,32);
    if(flags&~1u)fail("ctype vector delete unsupported",p);
    if(flags&1)ssss_owned_free(p);set_eax(c,p);
}
static void ssss_ctype_is(X86*c){set_eax(c,(ssss_classic_mask(uint16_t(arg(c,1)))&arg(c,0))!=0);}
static void ssss_ctype_range(X86*c){
    uint32_t a=arg(c,0),b=arg(c,1),out=arg(c,2);
    if(a>b||(b-a)%2)fail("invalid ctype range",a);
    range(a,b-a);range(out,b-a);
    for(uint32_t i=0;i<b-a;i+=2)wr16(out+i,ssss_classic_mask(rd16(a+i)));
    set_eax(c,b);
}
template<bool Is> static void ssss_ctype_scan(X86*c){
    uint32_t m=arg(c,0),a=arg(c,1),b=arg(c,2);
    if(a>b||(b-a)%2)fail("invalid ctype scan",a);range(a,b-a);
    while(a<b&&bool(ssss_classic_mask(rd16(a))&m)!=Is)a+=2;set_eax(c,a);
}
template<bool Upper> static uint16_t ssss_ctype_case(uint16_t ch){
    return Upper?(ch>='a'&&ch<='z'?ch-32:ch):(ch>='A'&&ch<='Z'?ch+32:ch);
}
template<bool Upper> static void ssss_ctype_case_ch(X86*c){set_eax(c,ssss_ctype_case<Upper>(uint16_t(arg(c,0))));}
template<bool Upper> static void ssss_ctype_case_range(X86*c){
    uint32_t a=arg(c,0),b=arg(c,1);if(a>b||(b-a)%2)fail("invalid ctype case range",a);range(a,b-a);
    for(;a<b;a+=2)wr16(a,ssss_ctype_case<Upper>(rd16(a)));set_eax(c,b);
}
static void ssss_ctype_widen_ch(X86*c){set_eax(c,uint8_t(arg(c,0)));}
static void ssss_ctype_widen_range(X86*c){
    uint32_t a=arg(c,0),b=arg(c,1),d=arg(c,2);if(a>b||b-a>GUEST_SIZE/2)fail("invalid ctype widen range",a);
    range(a,b-a);range(d,2ull*(b-a));
    for(uint32_t i=0;i<b-a;++i)wr16(d+2*i,rd8(a+i));set_eax(c,b);
}
static void ssss_ctype_narrow_ch(X86*c){
    uint32_t ch=arg(c,0)&65535;set_eax(c,ch<=255?ch:uint8_t(arg(c,1)));
}
static void ssss_ctype_narrow_range(X86*c){
    uint32_t a=arg(c,0),b=arg(c,1),d=arg(c,3),fallback=uint8_t(arg(c,2));
    if(a>b||(b-a)%2)fail("invalid ctype narrow range",a);range(a,b-a);range(d,(b-a)/2);
    for(uint32_t i=0;i<(b-a)/2;++i){uint16_t ch=rd16(a+2*i);wr8(d+i,ch<=255?ch:fallback);}
    set_eax(c,b);
}
static void ssss_ctype_vt(uint32_t vt){
    ssss_io_rtti(vt,0,0,{{".?AV?$ctype@_W@std@@",2,0,-1,0,0},{".?AVctype_base@std@@",1,0,-1,0,0},{".?AVfacet@locale@std@@",0,0,-1,0,0}});
    struct M{void(*fn)(X86*);uint8_t n;};
    const M m[]={{ssss_ctype_delete,1},{ssss_ctype_range,3},{ssss_ctype_is,2},{ssss_ctype_scan<true>,3},{ssss_ctype_scan<false>,3},
        {ssss_ctype_case_range<false>,2},{ssss_ctype_case_ch<false>,1},{ssss_ctype_case_range<true>,2},{ssss_ctype_case_ch<true>,1},
        {ssss_ctype_widen_range,3},{ssss_ctype_widen_ch,1},{ssss_ctype_narrow_range,4},{ssss_ctype_narrow_ch,2}};
    for(unsigned i=0;i<13;++i)wr32(vt+4*i,ssss_obj_tramp("__ssss_ctype_"+std::to_string(i),m[i].fn,m[i].n));
}
static void ssss_widen(X86*c){
    uint32_t obj=c->r[R_ECX],v=arg(c,0);range(obj,8);
    set_eax(c,uint32_t(ssss_stream_virtual(c,obj,10,&v,1))&65535);
}
static void ssss_getcat(X86*c){
    uint32_t dest=arg(c,0),loc=arg(c,1);
    if(dest){range(dest,4);
        if(!rd32(dest)){
            if(loc){range(loc,4);if(rd32(loc)!=ssss_classic_loc())fail("nonclassic ctype locale unsupported",loc);}
            uint32_t p=ssss_obj_alloc(32),vt=imports_alloc_data("msvcp100.dll","__ssss_classic_ctype_vt");
            if(!vt)fail("missing ctype vtable");wr32(p,vt);wr32(dest,p);
        }
    }
    set_eax(c,2); // LC_CTYPE
}
template<unsigned U,SsssIoKind K> static void ssss_register_vt(){
    std::string n="??_7"+ssss_io_name(U,K)+"6B@";
    if constexpr(K==IoBuf)imports_register_data_init("msvcp100.dll",n.c_str(),60,ssss_sb_vt<U>,4);
    else imports_register_data_init("msvcp100.dll",n.c_str(),4,ssss_io_vt<U,K>,4);
}
template<unsigned U> static void ssss_register_objects_width(){
    std::string t=U==1?"D":"_W",sb=ssss_io_name(U,IoBuf),ios=ssss_io_name(U,IoBase),both=ssss_io_name(U,IoBoth),out=ssss_io_name(U,IoOut),in=ssss_io_name(U,IoIn);
    ssss_stream_add("??0"+sb+"IAE@XZ",0,ssss_sb_ctor<U>);
    ssss_stream_add("??1"+sb+"UAE@XZ",0,ssss_sb_dtor<U>);
    ssss_stream_add("??0"+ios+"IAE@XZ",0,ssss_ios_ctor_full<U>);
    ssss_stream_add("??1"+ios+"UAE@XZ",0,ssss_ios_dtor_full<U>);
    ssss_stream_add("??0"+both+"QAE@PAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@1@@Z",2,ssss_io_ctor<U,IoBoth>);
    ssss_stream_add("??1"+both+"UAE@XZ",0,ssss_io_nondelete<U,IoBoth>);
    ssss_stream_add("??0"+out+"QAE@PAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@1@_N@Z",3,ssss_io_ctor<U,IoOut>);
    ssss_stream_add("??1"+out+"UAE@XZ",0,ssss_io_nondelete<U,IoOut>);
    ssss_stream_add("??1"+in+"UAE@XZ",0,ssss_io_nondelete<U,IoIn>);
    ssss_register_vt<U,IoBuf>();ssss_register_vt<U,IoBase>();ssss_register_vt<U,IoOut>();ssss_register_vt<U,IoIn>();ssss_register_vt<U,IoBoth>();
}
static void ssss_register_object_family(){
    imports_register_data_init("msvcp100.dll","__ssss_classic_locimp",32,ssss_classic_loc_init);
    imports_register_data_init("msvcp100.dll","__ssss_classic_ctype_vt",52,ssss_ctype_vt,4);
    imports_register_data_init("msvcp100.dll","__ssss_vb8",8,ssss_vb_init<8>);
    imports_register_data_init("msvcp100.dll","__ssss_vb24",8,ssss_vb_init<24>);
    ssss_register_objects_width<1>();ssss_register_objects_width<2>();
    ssss_stream_add("?_Getgloballocale@locale@std@@CAPAV_Locimp@12@XZ",ARGC_CDECL,ssss_global_locale);
    ssss_stream_add("?_Getcat@?$ctype@_W@std@@SAIPAPBVfacet@locale@2@PBV42@@Z",ARGC_CDECL,ssss_getcat);
    ssss_stream_add("?widen@?$ctype@_W@std@@QBE_WD@Z",1,ssss_widen);
}
