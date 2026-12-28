    // Second-stage synthetic ABI tests: guest memory, exact stack cleanup and values.
    uint32_t a=heap_alloc(64,true),b=heap_alloc(64,true);
    CHECK(a&&b);
    if(a&&b){
        wr32(a,7);
        CHECK(invoke(c,"kernel32.dll","InterlockedExchangeAdd",{a,5},2)==7&&rd32(a)==12);
        CHECK(invoke(c,"kernel32.dll","InterlockedCompareExchange",{a,99,3},3)==12&&rd32(a)==12);
        CHECK(invoke(c,"kernel32.dll","InterlockedCompareExchange",{a,99,12},3)==12&&rd32(a)==99);
        for(unsigned i=0;i<4;++i){wr32(a+4*i,i+1);wr32(b+4*i,i+1);}
        CHECK(invoke(c,"user32.dll","EqualRect",{a,b},2)==1);
        CHECK(invoke(c,"user32.dll","OffsetRect",{a,10,20},3)==1&&rd32(a)==11&&rd32(a+4)==22&&rd32(a+8)==13&&rd32(a+12)==24);
        CHECK(invoke(c,"user32.dll","EqualRect",{a,b},2)==0);
        CHECK(invoke(c,"ws2_32.dll","htons",{0x1234},1)==0x3412);
        CHECK(invoke(c,"ws2_32.dll","ntohl",{0x12345678},1)==0x78563412);
        std::memcpy(gm_ptr(a),"abcdef",7);
        CHECK(invoke(c,crt,"memcpy_s",{b,16,a,7},ARGC_CDECL)==0&&!memcmp(gm_ptr(a),gm_ptr(b),7));
        CHECK(invoke(c,crt,"memcpy_s",{b,4,a,7},ARGC_CDECL)==34&&rd32(b)==0);
        CHECK(invoke(c,crt,"memmove_s",{a+1,15,a,6},ARGC_CDECL)==0&&!memcmp(gm_ptr(a),"aabcdef",7));
        wr16(a,'A');wr16(a+2,'B');wr16(a+4,0);
        uint32_t str=invoke(c,"oleaut32.dll","SysAllocString",{a},1);
        CHECK(str&&rd32(str-4)==4&&rd16(str)=='A'&&rd16(str+2)=='B'&&rd16(str+4)==0);
        if(str){invoke(c,"oleaut32.dll","SysFreeString",{str},1);CHECK(!heap_owns(str-4));}
        wr32(a,0xfffe0300);
        CHECK(invoke(c,"d3dx9_43.dll","D3DXGetShaderVersion",{a},1)==0xfffe0300);
        heap_free(a);heap_free(b);
    }
    for(const char* n:{"_acmdln","_commode","_fmode","__argc","__argv"}){
        uint32_t x=imports_alloc_data("msvcr100.dll",n),y=imports_alloc_data("msvcr80.dll",n);
        CHECK(x&&x==y);
    }
