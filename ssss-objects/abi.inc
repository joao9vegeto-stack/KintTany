    // Classic locale lifecycle and real VC10 x86 stream construction.
    // The prior 1076 checks remain intact. Hidden virtual-init arguments,
    // data IAT entries, base destructor vs deleting destructor, mutex and
    // reference ownership are exercised instead of only checking registration.
    uint32_t ob=heap_alloc(768,true);CHECK(ob);
    if(ob){
        const char*stl="msvcp100.dll";
        uint32_t locimp=invoke(c,stl,"?_Getgloballocale@locale@std@@CAPAV_Locimp@12@XZ",{},ARGC_CDECL);
        CHECK(locimp&&gm_str(rd32(locimp+24))=="C");
        uint32_t base_refs=rd32(locimp+4);
        for(unsigned u:{1u,2u}){
            std::string t=u==1?"D":"_W",suffix="@"+t+"U?$char_traits@"+t+"@std@@@std@@",
                sb="?$basic_streambuf"+suffix,io="?$basic_ios"+suffix,both="?$basic_iostream"+suffix,out="?$basic_ostream"+suffix;
            uint32_t p=ob,stream=ob+96,base=stream+24,buf=ob+256;
            memset(gm_ptr(ob),0,256);
            auto call=[&](uint32_t obj,const std::string&n,std::initializer_list<uint32_t>a,uint8_t argc){
                c.r[R_ECX]=obj;return invoke(c,stl,n.c_str(),a,argc);
            };
            CHECK(call(p,"??0"+sb+"IAE@XZ",{},0)==p);
            uint32_t lock=rd32(p+4),loc=rd32(p+56),vt=rd32(p);
            CHECK(lock&&heap_owns(lock)&&loc&&heap_owns(loc)&&rd32(loc)==locimp);
            CHECK(rd32(p+16)==p+8&&rd32(p+20)==p+12&&rd32(p+32)==p+24&&rd32(p+36)==p+28&&rd32(p+48)==p+40&&rd32(p+52)==p+44);
            CHECK(rd32(locimp+4)==base_refs+1&&vt&&rd32(vt+52));
            call(p,"?setp@"+sb+"IAEX"+(u==1?std::string("PAD"):std::string("PA_W"))+"0@Z",{buf,buf+4*u},2);
            CHECK(call(p,"?sputc@"+sb+"QAE"+(u==1?std::string("H"):std::string("G"))+t+"@Z",{'A'},1)=='A');
            CHECK((u==1?rd8(buf):rd16(buf))=='A'&&rd32(p+44)==3);
            CHECK(call(stream,"??0"+both+"QAE@PAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@1@@Z",{p,1},2)==stream);
            uint32_t sloc=rd32(base+48);
            CHECK(rd32(rd32(stream)+4)==24&&rd32(rd32(stream+16)+4)==8);
            CHECK(rd32(base+56)==p&&rd32(base+20)==0x201&&rd64(base+24)==6&&rd16(base+64)==' ');
            CHECK(sloc&&rd32(sloc)==locimp&&rd32(locimp+4)==base_refs+2);
            uint32_t ivt=imports_alloc_data(stl,("??_7"+both+"6B@").c_str());
            CHECK(ivt&&rd32(base)==ivt&&rd32(ivt)&&rd32(rd32(ivt-4)+4)==24);
            call(base,"??1"+both+"UAE@XZ",{},0);
            CHECK(heap_owns(sloc)&&rd32(locimp+4)==base_refs+2);
            call(base,"??1"+io+"UAE@XZ",{},0);
            CHECK(!heap_owns(sloc)&&rd32(locimp+4)==base_refs+1);
            call(p,"??1"+sb+"UAE@XZ",{},0);
            CHECK(!heap_owns(lock)&&!heap_owns(loc)&&rd32(locimp+4)==base_refs);
            memset(gm_ptr(stream),0,96);
            CHECK(call(stream,"??0"+out+"QAE@PAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@1@_N@Z",{0,0,1},3)==stream);
            CHECK(rd32(stream+8+12)==4&&rd32(stream+8+56)==0);
            call(stream+8,"??1"+out+"UAE@XZ",{},0);call(stream+8,"??1"+io+"UAE@XZ",{},0);
            CHECK(rd32(locimp+4)==base_refs);
            CHECK(call(stream,"??0"+io+"IAE@XZ",{},0)==stream);
            call(stream,"??1"+io+"UAE@XZ",{},0);CHECK(rd32(locimp+4)==base_refs);
        }
        uint32_t facet=ob+400,loc=ob+408;
        wr32(loc,locimp);wr32(facet,0);
        CHECK(invoke(c,stl,"?_Getcat@?$ctype@_W@std@@SAIPAPBVfacet@locale@2@PBV42@@Z",{facet,loc},ARGC_CDECL)==2);
        uint32_t f=rd32(facet);CHECK(f&&heap_owns(f)&&rd32(f+4)==0);
        if(f){
            CHECK(invoke(c,stl,"?_Getcat@?$ctype@_W@std@@SAIPAPBVfacet@locale@2@PBV42@@Z",{facet,loc},ARGC_CDECL)==2&&rd32(facet)==f);
            uint32_t vt=rd32(f),target=rd32(vt+40);
            // Test portable dispatch accepts only the explicitly selected
            // target, then executes the actual vtable method.
            ssss_test_fill_target=target;ssss_test_fill_dispatches=0;c.r[R_ECX]=f;
            CHECK(invoke(c,stl,"?widen@?$ctype@_W@std@@QBE_WD@Z",{'Z'},1)=='Z'&&ssss_test_fill_dispatches==1);
            c.r[R_ECX]=f;CHECK(invoke(c,stl,"?widen@?$ctype@_W@std@@QBE_WD@Z",{0xe7},1)==0xe7);
            ssss_test_fill_target=0;heap_free(f);
        }
        heap_free(ob);
    }
