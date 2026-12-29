
// VC10 bad_cast shares std::exception's 12-byte x86 object storage but has
// its own complete-object locator and two-entry class hierarchy. No throw
// or dynamic_cast handler is registered until native frame unwinding exists.
static void ssss_badcast_vtable(uint32_t vt){
    uint32_t p=heap_alloc(320,true);
    if(!p)fail("bad_cast RTTI allocation");
    uint32_t derived=p+32,base=p+96,hierarchy=p+160,array=p+180,d=p+192,b=p+224;
    const uint32_t tv=imports_alloc_data("msvcr80.dll","??_7type_info@@6B@");
    wr32(derived,tv);wr32(base,tv);
    const char dn[]=".?AVbad_cast@std@@",bn[]=".?AVexception@std@@";
    memcpy(gm_ptr(derived+8),dn,sizeof dn);memcpy(gm_ptr(base+8),bn,sizeof bn);
    wr32(p+12,derived);wr32(p+16,hierarchy);
    wr32(hierarchy+8,2);wr32(hierarchy+12,array);
    wr32(array,d);wr32(array+4,b);
    wr32(d,derived);wr32(d+4,1);wr32(d+12,END);
    wr32(b,base);wr32(b+12,END);
    wr32(vt-4,p);
    wr32(vt,imports_resolve("msvcr80.dll","??_Gexception@std@@UAEPAXI@Z"));
    wr32(vt+4,imports_resolve("msvcr80.dll","?what@exception@std@@UBEPBDXZ"));
}
static uint32_t ssss_badcast_table(){return imports_alloc_data("msvcr100.dll","??_7bad_cast@std@@6B@");}
static void ssss_badcast_message(X86*c){
    uint32_t obj=c->r[R_ECX];exception_initialize(obj,arg(c,0),true);
    wr32(obj,ssss_badcast_table());set_eax(c,obj);
}
static void ssss_badcast_copy(X86*c){
    exception_copy(c);wr32(c->r[R_ECX],ssss_badcast_table());
}
static void ssss_badcast_dtor(X86*c){
    uint32_t obj=c->r[R_ECX];
    memory(obj,12,"invalid bad_cast object");
    wr32(obj,imports_alloc_data("msvcr80.dll","??_7exception@std@@6B@"));
    exception_release(obj);
}
