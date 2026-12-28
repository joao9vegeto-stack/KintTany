    // Build 13 real failure, thiscall ECX receiver and callee stack cleanup.
    const char* stl="msvcp100.dll";
    uint32_t stlmem=heap_alloc(80,true);
    CHECK(stlmem!=0);
    if(stlmem){
        uint32_t x=stlmem,y=stlmem+4,px=stlmem+8,py=stlmem+16,it1=stlmem+24,it2=stlmem+32;
        wr32(x,0x12345678);wr32(y,0x87654321);c.r[R_ECX]=x;
        invoke(c,stl,"?_Orphan_all@_Container_base0@std@@QAEXXZ",{},0);
        CHECK(rd32(x)==0x12345678);
        c.r[R_ECX]=x;invoke(c,stl,"?_Swap_all@_Container_base0@std@@QAEXAAU12@@Z",{y},1);
        CHECK(rd32(x)==0x12345678&&rd32(y)==0x87654321);
        c.r[R_ECX]=x;CHECK(invoke(c,stl,"??0_Container_base12@std@@QAE@XZ",{},0)==x&&rd32(x)==0);
        c.r[R_ECX]=y;CHECK(invoke(c,stl,"??0_Container_base12@std@@QAE@XZ",{},0)==y&&rd32(y)==0);
        wr32(x,px);wr32(y,py);wr32(px,x);wr32(py,y);wr32(px+4,it1);
        wr32(it1,px);wr32(it1+4,it2);wr32(it2,px);
        c.r[R_ECX]=x;invoke(c,stl,"?_Swap_all@_Container_base12@std@@QAEXAAU12@@Z",{y},1);
        CHECK(rd32(x)==py&&rd32(y)==px&&rd32(py)==x&&rd32(px)==y);
        c.r[R_ECX]=y;invoke(c,stl,"?_Orphan_all@_Container_base12@std@@QAEXXZ",{},0);
        CHECK(!rd32(px+4)&&!rd32(it1)&&!rd32(it1+4)&&!rd32(it2)&&!rd32(it2+4));
        c.r[R_ECX]=y;invoke(c,stl,"??1_Container_base12@std@@QAE@XZ",{},0);
        CHECK(rd32(y)==px);
        uint32_t lock=stlmem+40,lock2=stlmem+44;
        c.r[R_ECX]=lock;CHECK(invoke(c,stl,"??0_Lockit@std@@QAE@H@Z",{3},1)==lock&&rd32(lock)==3);
        c.r[R_ECX]=lock2;CHECK(invoke(c,stl,"??0_Lockit@std@@QAE@H@Z",{3},1)==lock2&&rd32(lock2)==3);
        c.r[R_ECX]=lock2;invoke(c,stl,"??1_Lockit@std@@QAE@XZ",{},0);
        c.r[R_ECX]=lock;invoke(c,stl,"??1_Lockit@std@@QAE@XZ",{},0);
        heap_free(stlmem);
    }
    uint32_t badoff=imports_alloc_data(stl,"?_BADOFF@std@@3_JB");
    CHECK(badoff&&rd64(badoff)==UINT64_MAX);
