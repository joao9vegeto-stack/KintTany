    // VC10 x86 virtual inheritance and hidden aggregate return ABI.
    uint32_t fm=heap_alloc(512,true);CHECK(fm);
    if(fm){
        uint32_t ios=fm,os=fm+80,vb=fm+160,sb=fm+176,vt=fm+240,loc=fm+304,imp=fm+320,ret=fm+352,id=fm+368;
        const char* stl="msvcp100.dll";
        for(unsigned u:{1u,2u}){
            std::string t=u==1?"D":"_W",suffix="@"+t+"U?$char_traits@"+t+"@std@@@std@@";
            std::string cls="?$basic_ios"+suffix,osc="?$basic_ostream"+suffix;
            auto call=[&](uint32_t obj,const std::string&name,std::initializer_list<uint32_t>args,uint8_t n){
                c.r[R_ECX]=obj;return invoke(c,stl,name.c_str(),args,n);
            };
            memset(gm_ptr(ios),0,72);wr32(ios+56,sb);wr32(ios+60,os);wr16(ios+64,u==1?0x41:0x20ac);
            CHECK(call(ios,"?fill@"+cls+"QBE"+t+"XZ",{},0)==(u==1?0x41u:0x20acu));
            CHECK(call(ios,"?tie@"+cls+"QBEPAV?$basic_ostream@"+t+"U?$char_traits@"+t+"@std@@@2@XZ",{},0)==os);
            CHECK(call(ios,"?rdbuf@"+cls+"QBEPAV?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@2@XZ",{},0)==sb);
            call(ios,"?setstate@"+cls+"QAEXH_N@Z",{1,0},2);CHECK(rd32(ios+12)==1);
            wr32(ios+56,0);call(ios,"?setstate@"+cls+"QAEXH_N@Z",{2,0},2);CHECK(rd32(ios+12)==7);
            // Virtual base placed before the receiver to test signed offsets.
            wr32(os,vb);wr32(vb+4,uint32_t(int32_t(ios-os)));wr32(ios+12,0);wr32(ios+56,sb);
            wr32(sb,vt);
            uint32_t sync=imports_alloc_trampoline("ssss_test.dll","FamilySync",ssss_family_test_sync,0);
            wr32(vt+52,sync);ssss_test_fill_target=sync;ssss_test_fill_dispatches=0;
            ssss_family_sync_result=0;
            CHECK(call(os,"?flush@"+osc+"QAEAAV12@XZ",{},0)==os&&rd32(ios+12)==0&&ssss_test_fill_dispatches==1);
            call(os,"?_Osfx@"+osc+"QAEXXZ",{},0);CHECK(ssss_test_fill_dispatches==1);
            wr32(ios+20,2);ssss_family_sync_result=UINT32_MAX;
            call(os,"?_Osfx@"+osc+"QAEXXZ",{},0);CHECK(rd32(ios+12)==4&&ssss_test_fill_dispatches==2);
            ssss_test_fill_target=0;
        }
        wr32(imp+4,1);wr32(loc,imp);wr32(ios+48,loc);
        c.r[R_ECX]=ios;CHECK(invoke(c,stl,"?getloc@ios_base@std@@QBE?AVlocale@2@XZ",{ret},1)==ret&&rd32(ret)==imp&&rd32(imp+4)==2);
        c.r[R_ECX]=imp;invoke(c,stl,"?_Incref@facet@locale@std@@QAEXXZ",{},0);CHECK(rd32(imp+4)==3);
        for(unsigned n=2;n>0;--n){c.r[R_ECX]=imp;CHECK(invoke(c,stl,"?_Decref@facet@locale@std@@QAEPAV123@XZ",{},0)==0&&rd32(imp+4)==n);}
        c.r[R_ECX]=imp;CHECK(invoke(c,stl,"?_Decref@facet@locale@std@@QAEPAV123@XZ",{},0)==imp&&rd32(imp+4)==0);
        uint32_t facet_id=imports_alloc_data(stl,"?id@?$ctype@_W@std@@2V0locale@2@A");CHECK(facet_id);
        if(facet_id){
            c.r[R_ECX]=facet_id;uint32_t a=invoke(c,stl,"??Bid@locale@std@@QAEIXZ",{},0);CHECK(a&&rd32(facet_id)==a);
            c.r[R_ECX]=id;uint32_t b=invoke(c,stl,"??Bid@locale@std@@QAEIXZ",{},0);CHECK(b>a&&rd32(id)==b);
            c.r[R_ECX]=facet_id;CHECK(invoke(c,stl,"??Bid@locale@std@@QAEIXZ",{},0)==a);
        }
        uint32_t cached=heap_alloc(32,true);CHECK(cached);
        if(cached){wr32(id+4,cached);c.r[R_ECX]=id;invoke(c,crt,"?_type_info_dtor_internal_method@type_info@@QAEXXZ",{},0);CHECK(!heap_owns(cached)&&rd32(id+4)==0);}
        heap_free(fm);
    }
