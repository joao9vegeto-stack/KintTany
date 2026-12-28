    // Dependency regression: actual ordinal imports, Windows family numbers,
    // exact stdcall / thiscall stack cleanup, guest buffers, profile defaults.
    const char*net="ws2_32.dll",*ole="oleaut32.dll";
    CHECK(invoke(c,net,"ord8",{0x12345678},1)==0x78563412);
    CHECK(invoke(c,net,"ord9",{0x1234},1)==0x3412);
    CHECK(invoke(c,net,"ord14",{0x78563412},1)==0x12345678);
    CHECK(invoke(c,net,"ord15",{0x3412},1)==0x1234);
    uint32_t dep=heap_alloc(2048,true);CHECK(dep);
    if(dep){
        uint32_t str=dep,bin=dep+128,dst=dep+256,wide=dep+512,w2=dep+640,info=dep+768,info2=dep+896;
        std::memcpy(gm_ptr(str),"127.0.0.1",10);
        CHECK(invoke(c,net,"inet_pton",{2,str,bin},3)==1&&rd8(bin)==127&&rd8(bin+3)==1);
        CHECK(invoke(c,net,"inet_ntop",{2,bin,dst,64},4)==dst&&!strcmp((char*)gm_ptr(dst),"127.0.0.1"));
        std::memcpy(gm_ptr(str),"::1",4);
        CHECK(invoke(c,net,"inet_pton",{23,str,bin},3)==1&&rd8(bin+15)==1);
        CHECK(invoke(c,net,"inet_ntop",{23,bin,dst,64},4)==dst&&!strcmp((char*)gm_ptr(dst),"::1"));
        CHECK(invoke(c,net,"inet_pton",{999,str,bin},3)==UINT32_MAX);
        CHECK(invoke(c,net,"WSAGetLastError",{},0)==10047);
        wr32(bin,2);wr32(bin+4,11);wr32(bin+8,29);
        CHECK(invoke(c,net,"ord151",{29,bin},2)==1);
        CHECK(invoke(c,net,"ord151",{30,bin},2)==0);
        wr16(wide,'A');wr16(wide+2,0);wr16(w2,'B');wr16(w2+2,0);
        CHECK(invoke(c,"shlwapi.dll","StrCatW",{wide,w2},2)==wide&&rd16(wide+2)=='B'&&rd16(wide+4)==0);
        uint32_t bs=invoke(c,ole,"ord2",{wide},1);
        CHECK(bs&&rd32(bs-4)==4&&rd16(bs)=='A'&&rd16(bs+2)=='B');
        if(bs){invoke(c,ole,"ord6",{bs},1);CHECK(!heap_owns(bs-4));}
        CHECK(invoke(c,"shlwapi.dll","PathFileExistsW",{0},1)==0);
        CHECK(invoke(c,"shlwapi.dll","PathIsDirectoryW",{0},1)==0);
        CHECK(invoke(c,"shell32.dll","SHGetFolderPathW",{0,5,0,0,0},5)==0x80070057u);
        CHECK(invoke(c,"shell32.dll","SHGetSpecialFolderPathW",{0,0,5,0},4)==0);
        CHECK(invoke(c,"kernel32.dll","GetFileTime",{0xdeadbeef,0,0,0},4)==0);
        uint32_t ev=invoke(c,"kernel32.dll","CreateEventA",{0,0,0,0},4);
        CHECK(ev);
        if(ev){
            CHECK(invoke(c,"kernel32.dll","SetHandleInformation",{ev,2,2},3)==1);
            CHECK(invoke(c,"kernel32.dll","CloseHandle",{ev},1)==0);
            CHECK(invoke(c,"kernel32.dll","SetHandleInformation",{ev,2,0},3)==1);
            CHECK(invoke(c,"kernel32.dll","CloseHandle",{ev},1)==1);
        }
        CHECK(invoke(c,"kernel32.dll","GetPrivateProfileStringA",{0,0,0,0,0,0},6)==0);
        CHECK(invoke(c,"kernel32.dll","GetPrivateProfileSectionNamesA",{0,0,0},3)==0);
        CHECK(invoke(c,"kernel32.dll","WritePrivateProfileStringA",{0,0,0,0},4)==1);
        CHECK(invoke(c,"user32.dll","MapVirtualKeyExW",{'A',0,0},3)==30);
        CHECK(invoke(c,"user32.dll","RegisterClassExW",{0},1)==0);
        std::memcpy(gm_ptr(info+8),".?AVexample@@",14);std::memcpy(gm_ptr(info2+8),".?AVexample@@",14);
        c.r[R_ECX]=info;CHECK(invoke(c,crt,"??8type_info@@QBE_NABV0@@Z",{info2},1)==1);
        wr8(info2+12,'z');c.r[R_ECX]=info;CHECK(invoke(c,crt,"??9type_info@@QBE_NABV0@@Z",{info2},1)==1);
        uint32_t ex=dep+1024;std::memcpy(gm_ptr(str),"test exception",15);wr32(bin,str);
        c.r[R_ECX]=ex;CHECK(invoke(c,crt,"??0exception@std@@QAE@ABQBD@Z",{bin},1)==ex);
        c.r[R_ECX]=ex;uint32_t message=invoke(c,crt,"?what@exception@std@@UBEPBDXZ",{},0);
        CHECK(message&&!strcmp((char*)gm_ptr(message),"test exception"));
        c.r[R_ECX]=ex;invoke(c,crt,"??1exception@std@@UAE@XZ",{},0);
        CHECK(invoke(c,"msvcp100.dll","?uncaught_exception@std@@YA_NXZ",{},ARGC_CDECL)==0);
        heap_free(dep);
    }
