// VC10 x86 public single inheritance RTTI. Complex hierarchies and
// failed reference casts explicitly diagnose instead of inventing results.
static void ssss_dynamic_cast(X86*c){
    uint32_t obj=arg(c,0),src=arg(c,2),dst=arg(c,3),isref=arg(c,4);
    auto miss=[&](){if(isref)fail("VC10 failed reference cast requires bad_cast",obj);set_eax(c,0);};
    if(!obj){miss();return;}
    uint32_t vf=add(obj,int32_t(arg(c,1)),4,"invalid dynamic_cast vfptr");
    uint32_t col=rd32(add(rd32(vf),-4,4,"invalid dynamic_cast locator pointer"));
    memory(col,20,"invalid dynamic_cast locator");
    if(rd32(col)!=0||rd32(col+8)||rd32(col+4)>INT32_MAX)fail("unsupported RTTI construction locator",col);
    uint32_t complete=add(vf,-int32_t(rd32(col+4)),1,"invalid complete object");
    uint32_t hier=rd32(col+16);memory(hier,16,"invalid RTTI hierarchy");
    if(rd32(hier+4))fail("unsupported non-single-inheritance dynamic_cast",hier);
    uint32_t n=rd32(hier+8),arr=rd32(hier+12);
    if(!n||n>MAX_TYPES)fail("invalid RTTI base count",hier);
    memory(arr,n*4,"invalid RTTI base array");
    const char*source=type_name(src),*target=type_name(dst);
    bool found=false;uint32_t answer=0;
    for(uint32_t i=0;i<n;++i){
        uint32_t d=rd32(arr+4*i);memory(d,24,"invalid RTTI base descriptor");
        if(rd32(d+20)&0x0fu)continue;
        if(int32_t(rd32(d+12))!=-1)fail("virtual RTTI base unsupported",d);
        uint32_t at=adjust(complete,d+8);const char*name=type_name(rd32(d));
        if(at==obj&&!std::strcmp(name,source))found=true;
        if(!std::strcmp(name,target)){if(answer&&answer!=at){miss();return;}answer=at;}
    }
    if(!found||!answer){miss();return;}set_eax(c,answer);
}
// VC10 length_error/out_of_range use a 12-byte exception object, unlike
// the VC8 40-byte logic_error object. Build independent throw metadata,
// retain the full message, and destroy the original guest allocation.
static uint64_t ssss_named_gen=~uint64_t(0);
static uint32_t ssss_named_info[2],ssss_named_vt[3];
static void ssss_named_init();
template<unsigned K> static void ssss_named_copy(X86*c){
    ssss_named_init();exception_copy(c);
    if constexpr(K<3)wr32(c->r[R_ECX],ssss_named_vt[K]);
}
static void ssss_named_destroy(X86*c){
    uint32_t p=c->r[R_ECX];exception_release(p);heap_free(p);
}
static void ssss_named_init(){
    uint64_t gen=mem_generation();if(gen==ssss_named_gen)return;
    ssss_named_gen=gen;
    const char*names[]={".?AVlength_error@std@@",".?AVout_of_range@std@@",".?AVlogic_error@std@@",".?AVexception@std@@"};
    uint32_t td[4];
    for(unsigned i=0;i<4;++i){
        td[i]=heap_alloc(64,true);if(!td[i])fail("VC10 exception RTTI allocation");
        wr32(td[i],imports_alloc_data("msvcr80.dll","??_7type_info@@6B@"));
        memcpy(gm_ptr(td[i]+8),names[i],strlen(names[i])+1);
    }
    uint32_t copy[4]={
        imports_alloc_trampoline("msvcp100.dll","__ssss_length_copy",ssss_named_copy<0>,1),
        imports_alloc_trampoline("msvcp100.dll","__ssss_range_copy",ssss_named_copy<1>,1),
        imports_alloc_trampoline("msvcp100.dll","__ssss_logic_copy",ssss_named_copy<2>,1),
        imports_alloc_trampoline("msvcp100.dll","__ssss_exception_copy",ssss_named_copy<3>,1)};
    uint32_t destroy=imports_alloc_trampoline("msvcp100.dll","__ssss_named_destroy",ssss_named_destroy,0);
    for(unsigned k=0;k<3;++k){
        uint32_t p=heap_alloc(512,true);if(!p)fail("VC10 exception metadata allocation");
        uint32_t col=p+160,hier=p+192,arr=p+216,vt=p+416;
        ssss_named_vt[k]=vt;unsigned count=k==2?2:3;
        wr32(col+12,td[k]);wr32(col+16,hier);wr32(hier+8,count);wr32(hier+12,arr);
        for(unsigned j=0;j<count;++j){
            unsigned idx=j==0?k:(j+1==count?3:2);
            uint32_t d=p+240+j*28;wr32(arr+4*j,d);wr32(d,td[idx]);
            wr32(d+4,count-j-1);wr32(d+12,UINT32_MAX);
        }
        wr32(vt-4,col);wr32(vt,imports_resolve("msvcr80.dll","??_Gexception@std@@UAEPAXI@Z"));
        wr32(vt+4,imports_resolve("msvcr80.dll","?what@exception@std@@UBEPBDXZ"));
        if(k==2)continue;
        ssss_named_info[k]=p;wr32(p+4,destroy);wr32(p+12,p+16);wr32(p+16,3);
        for(unsigned j=0;j<3;++j){
            unsigned idx=j==0?k:(j==1?2:3);uint32_t ct=p+40+j*28;
            wr32(p+20+j*4,ct);wr32(ct+4,td[idx]);wr32(ct+12,UINT32_MAX);
            wr32(ct+20,12);wr32(ct+24,copy[idx]);
        }
    }
}
template<unsigned K> static void ssss_named_throw(X86*c){
    ssss_named_init();uint32_t p=heap_alloc(12,true);if(!p)fail("VC10 exception allocation");
    exception_initialize(p,arg(c,0),true);wr32(p,ssss_named_vt[K]);
    dispatch(c,new Exception{p,ssss_named_info[K]});
}
