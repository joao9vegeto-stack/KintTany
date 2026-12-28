    // Locale ABI and allocation lifetime, multibyte conversion, legacy paths.
    uint32_t locmem=heap_alloc(1024,true);CHECK(locmem!=0);
    if(locmem){
        const uint32_t s=locmem,d=locmem+128,e=locmem+256,f=locmem+384,g=locmem+512,h=locmem+640;
        std::memcpy(gm_ptr(s),"C",2);
        uint32_t loc=invoke(c,crt,"_create_locale",{0,s},ARGC_CDECL);
        CHECK(loc&&heap_owns(loc));
        if(loc){uint32_t li=rd32(loc),mb=rd32(loc+4);CHECK(li&&mb&&rd32(li)==1&&rd32(li+172)==1&&rd32(mb)==1);invoke(c,crt,"_free_locale",{loc},ARGC_CDECL);CHECK(!heap_owns(loc));}
        std::memcpy(gm_ptr(s),".1252",6);loc=invoke(c,crt,"_create_locale",{0,s},ARGC_CDECL);
        CHECK(loc&&rd32(rd32(loc)+4)==1252);if(loc)invoke(c,crt,"_free_locale",{loc},ARGC_CDECL);
        std::memcpy(gm_ptr(s),"not-a-locale",13);CHECK(!invoke(c,crt,"_create_locale",{0,s},ARGC_CDECL));
        std::memcpy(gm_ptr(s),"Hello",6);
        CHECK(invoke(c,crt,"mbstowcs",{d,s,32},ARGC_CDECL)==5&&rd16(d)=='H'&&rd16(d+10)==0);
        CHECK(invoke(c,crt,"wcstombs",{e,d,32},ARGC_CDECL)==5&&!memcmp(gm_ptr(e),"Hello",6));
        CHECK(invoke(c,crt,"mbstowcs",{0,s,0},ARGC_CDECL)==5);
        std::memcpy(gm_ptr(s),"C:\\SSSS\\resource.cpk",21);
        invoke(c,crt,"_splitpath",{s,d,e,f,g},ARGC_CDECL);
        CHECK(!strcmp((char*)gm_ptr(d),"C:")&&!strcmp((char*)gm_ptr(e),"\\SSSS\\")&&!strcmp((char*)gm_ptr(f),"resource")&&!strcmp((char*)gm_ptr(g),".cpk"));
        invoke(c,crt,"_makepath",{h,d,e,f,g},ARGC_CDECL);CHECK(!strcmp((char*)gm_ptr(s),(char*)gm_ptr(h)));
        CHECK(invoke(c,crt,"ldiv",{uint32_t(-17),5},ARGC_CDECL)==uint32_t(-3)&&c.r[R_EDX]==uint32_t(-2));
        CHECK(invoke(c,crt,"fopen_s",{d,0,0},ARGC_CDECL)==22&&rd32(d)==0);
        heap_free(locmem);
    }
