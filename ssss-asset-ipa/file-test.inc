    {
        uint32_t p=heap_alloc(128,true);
        CHECK(p&&gm_valid(p,128));
        if(p){
            const char name[]="ssss_seek_fixture.bin";
            memcpy(gm_ptr(p),name,sizeof name);
            uint32_t h=invoke(c,"kernel32.dll","CreateFileA",{p,0x80000000u,1,0,3,0,0},7);
            CHECK(h&&h!=0xffffffffu);
            if(h&&h!=0xffffffffu){
                const uint32_t hi=p+48,buf=p+56,n=p+60;
                CHECK(invoke(c,"kernel32.dll","GetFileSize",{h,hi},2)==0x80000001u);
                CHECK(rd32(hi)==1);
                struct Point{uint32_t low,high,byte;};
                for(const auto&v: {Point{0x80000000u,0,0x31},Point{0xffffffffu,0,0x42},
                                    Point{1,1,0x53},Point{0x80000000u,1,0x64}}){
                    wr32(hi,v.high);
                    CHECK(invoke(c,"kernel32.dll","SetFilePointer",{h,v.low,hi,0},4)==v.low);
                    CHECK(rd32(hi)==v.high);
                    CHECK(invoke(c,"kernel32.dll","GetLastError",{},0)==0);
                    CHECK(invoke(c,"kernel32.dll","ReadFile",{h,buf,1,n,0},5)==1);
                    CHECK(rd32(n)==1&&rd8(buf)==v.byte);
                }
                wr32(hi,0xffffffffu);
                CHECK(invoke(c,"kernel32.dll","SetFilePointer",{h,0xffffffffu,hi,1},4)==0x80000000u);
                CHECK(rd32(hi)==1);
                CHECK(invoke(c,"kernel32.dll","ReadFile",{h,buf,1,n,0},5)==1&&rd32(n)==1&&rd8(buf)==0x64);
                CHECK(invoke(c,"kernel32.dll","SetFilePointer",{h,0,hi,3},4)==0xffffffffu);
                CHECK(invoke(c,"kernel32.dll","GetLastError",{},0)==87);
                CHECK(invoke(c,"kernel32.dll","CloseHandle",{h},1)==1);
            }
            heap_free(p);
        }
    }
