    // VC10 startup regressions: real app type storage, cdecl stack and onexit list.
    invoke(c,crt,"__set_app_type",{2},ARGC_CDECL);
    CHECK(invoke(c,crt,"_query_app_type",{},ARGC_CDECL)==2);
    invoke(c,crt,"__set_app_type",{1},ARGC_CDECL);
    CHECK(invoke(c,crt,"_query_app_type",{},ARGC_CDECL)==1);
    invoke(c,crt,"__setusermatherr",{0},ARGC_CDECL);
    CHECK(invoke(c,crt,"_configthreadlocale",{0},ARGC_CDECL)==2);
    CHECK(invoke(c,crt,"_configthreadlocale",{2},ARGC_CDECL)==2);
    CHECK(invoke(c,crt,"_configthreadlocale",{1},ARGC_CDECL)==UINT32_MAX);
    CHECK(invoke(c,crt,"_ismbblead",{0x81},ARGC_CDECL)==0);
    uint32_t list=heap_alloc(8,true);
    if(list){
        uint32_t fn=IMAGE_BASE+0x1000;
        CHECK(invoke(c,crt,"__dllonexit",{fn,list,list+4},ARGC_CDECL)==fn);
        uint32_t table=rd32(list);
        CHECK(table&&heap_owns(table)&&rd32(list+4)==table+4&&rd32(table)==fn);
        CHECK(invoke(c,crt,"__dllonexit",{fn+4,list,list+4},ARGC_CDECL)==fn+4);
        table=rd32(list);
        CHECK(rd32(list+4)==table+8&&rd32(table+4)==fn+4);
        heap_free(table);heap_free(list);
    }
