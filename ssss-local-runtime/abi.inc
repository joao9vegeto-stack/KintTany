    // Numeric offline addrinfo: real list layout, 16/28-byte sockaddr and
    // guest-owned allocation lifetime. No network is available or claimed.
    uint32_t offmem=heap_alloc(512,true);CHECK(offmem!=0);
    if(offmem){
        uint32_t node=offmem,svc=offmem+128,hints=offmem+192,out=offmem+240;
        const char* ws="ws2_32.dll";
        memcpy(gm_ptr(node),"127.0.0.1",10);memcpy(gm_ptr(svc),"12345",6);
        wr32(hints,4);wr32(hints+4,2);wr32(hints+8,1);
        CHECK(invoke(c,ws,"getaddrinfo",{node,svc,hints,out},4)==0);
        uint32_t ai=rd32(out);CHECK(ai&&heap_owns(ai));
        if(ai){
            uint32_t sa=rd32(ai+24);
            CHECK(rd32(ai+4)==2&&rd32(ai+8)==1&&rd32(ai+12)==6&&rd32(ai+16)==16&&rd32(ai+28)==0);
            CHECK(rd16(sa)==2&&rd8(sa+2)==0x30&&rd8(sa+3)==0x39&&rd8(sa+4)==127&&rd8(sa+7)==1);
            invoke(c,ws,"freeaddrinfo",{ai},1);CHECK(!heap_owns(ai));
        }
        memcpy(gm_ptr(node),"::1",4);wr32(hints+4,23);wr32(hints+8,2);
        CHECK(invoke(c,ws,"getaddrinfo",{node,svc,hints,out},4)==0);
        ai=rd32(out);CHECK(ai&&heap_owns(ai));
        if(ai){
            uint32_t sa=rd32(ai+24);CHECK(rd32(ai+4)==23&&rd32(ai+12)==17&&rd32(ai+16)==28&&rd16(sa)==23&&rd8(sa+23)==1);
            invoke(c,ws,"freeaddrinfo",{ai},1);CHECK(!heap_owns(ai));
        }
        memset(gm_ptr(hints),0,32);memcpy(gm_ptr(node),"localhost",10);
        CHECK(invoke(c,ws,"getaddrinfo",{node,svc,hints,out},4)==0);
        ai=rd32(out);unsigned entries=0;
        for(uint32_t x=ai;x&&entries<5;x=rd32(x+28))++entries;
        CHECK(entries==4);
        if(ai)invoke(c,ws,"freeaddrinfo",{ai},1);
        memcpy(gm_ptr(node),"example.invalid",16);
        CHECK(invoke(c,ws,"getaddrinfo",{node,svc,hints,out},4)==10050&&rd32(out)==0);
        wr32(hints,4);CHECK(invoke(c,ws,"getaddrinfo",{node,svc,hints,out},4)==11001&&rd32(out)==0);
        CHECK(invoke(c,ws,"WSASocketW",{2,1,6,0,0,0},6)==UINT32_MAX);
        CHECK(invoke(c,ws,"WSAGetLastError",{},0)==10050);
        CHECK(invoke(c,"imagehlp.dll","MakeSureDirectoryPathExists",{0},1)==0);
        memcpy(gm_ptr(node),"C:\\",4);
        CHECK(invoke(c,"imagehlp.dll","MakeSureDirectoryPathExists",{node},1)==1);
        memcpy(gm_ptr(node),"C:\\bad*dir\\",12);
        CHECK(invoke(c,"imagehlp.dll","MakeSureDirectoryPathExists",{node},1)==0);
        heap_free(offmem);
    }
