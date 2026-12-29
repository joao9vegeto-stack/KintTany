{ // Isolate RTTI fixture names from all earlier injected ABI fixtures.

    uint32_t nm=heap_alloc(512,true);CHECK(nm);
    if(nm){
        uint32_t a=nm,b=nm+128,invalid=nm+256,r1=nm+400,r2=nm+416;
        const char*fn="?_name_internal_method@type_info@@QBEPBDPAU__type_info_node@@@Z";
        const char*simple=".?AVWidget@demo@@",*templ=".?AV?$vector@HV?$allocator@H@std@@@std@@";
        memcpy(gm_ptr(a+8),simple,strlen(simple)+1);
        memcpy(gm_ptr(b+8),templ,strlen(templ)+1);
        memcpy(gm_ptr(invalid+8),".invalid",9);
        c.r[R_ECX]=a;uint32_t p=invoke(c,crt,fn,{r1},1);
        CHECK(p&&heap_owns(p)&&gm_str(p)=="class demo::Widget");
        c.r[R_ECX]=a;CHECK(invoke(c,crt,fn,{r1},1)==p);
        c.r[R_ECX]=b;uint32_t q=invoke(c,crt,fn,{r2},1);
        CHECK(q&&heap_owns(q)&&gm_str(q).find("std::vector<int")!=std::string::npos&&gm_str(q).find("std::allocator<int>")!=std::string::npos);
        c.r[R_ECX]=invalid;CHECK(invoke(c,crt,fn,{r1},1)==0&&rd32(invalid+4)==0);
        invoke(c,crt,"__clean_type_info_names_internal",{r1},ARGC_CDECL);
        CHECK(!heap_owns(p)&&rd32(a+4)==0&&heap_owns(q)&&rd32(b+4)==q);
        c.r[R_ECX]=b;invoke(c,crt,"?_type_info_dtor_internal_method@type_info@@QAEXXZ",{},0);
        CHECK(!heap_owns(q)&&rd32(b+4)==0);
        invoke(c,crt,"__clean_type_info_names_internal",{r2},ARGC_CDECL);
        heap_free(nm);
    }
}
