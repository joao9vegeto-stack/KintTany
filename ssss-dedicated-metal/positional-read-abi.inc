    {
        // Real guest ABI on the existing sparse >6GiB file, not a mock.
        uint32_t p=heap_alloc(128,true);CHECK(p&&gm_valid(p,128));
        if(p){
            const char name[]="ssss_seek_fixture.bin";memcpy(gm_ptr(p),name,sizeof name);
            const uint32_t ov=p+48,out=p+80,n=p+84,hi=p+88;
            for(uint32_t flags:{0u,0x40000000u}){
                uint32_t h=invoke(c,"kernel32.dll","CreateFileA",{p,0x80000000u,1,0,3,flags,0},7);
                CHECK(h&&h!=0xffffffffu);
                if(!h||h==0xffffffffu)continue;
                wr32(hi,0);
                CHECK(invoke(c,"kernel32.dll","SetFilePointer",{h,17,hi,0},4)==17);
                struct Point{uint32_t lo,hi,b;};
                for(const auto&v:{Point{1,1,0x53},Point{0x80000000u,0,0x31},Point{0xffffffffu,0,0x42},Point{0x80000000u,1,0x64}}){
                    memset(gm_ptr(ov),0,20);wr32(ov+8,v.lo);wr32(ov+12,v.hi);wr32(n,0xdeadbeef);
                    CHECK(invoke(c,"kernel32.dll","ReadFile",{h,out,1,n,ov},5)==1);
                    CHECK(rd32(n)==1&&rd8(out)==v.b&&rd32(ov)==0&&rd32(ov+4)==1);
                    const uint64_t start=(uint64_t(v.hi)<<32)|v.lo;
                    const uint64_t expected=flags?start:start+1;
                    CHECK(rd32(ov+8)==uint32_t(expected)&&rd32(ov+12)==uint32_t(expected>>32));
                    wr32(hi,0);
                    uint64_t cur=invoke(c,"kernel32.dll","SetFilePointer",{h,0,hi,1},4);
                    cur|=uint64_t(rd32(hi))<<32;CHECK(cur==(flags?17:expected));
                }
                memset(gm_ptr(ov),0,20);wr32(ov+8,0x80000001u);wr32(ov+12,1);wr32(n,123);
                CHECK(invoke(c,"kernel32.dll","ReadFile",{h,out,1,n,ov},5)==0);
                CHECK(rd32(n)==0&&rd32(ov+4)==0&&invoke(c,"kernel32.dll","GetLastError",{},0)==38);
                CHECK(invoke(c,"kernel32.dll","ReadFile",{h,out,1,n,1},5)==0);
                CHECK(invoke(c,"kernel32.dll","CloseHandle",{h},1)==1);
            }
            heap_free(p);
        }
        fprintf(stderr,"SSSS_POSITIONAL_READ_ABI_TESTED\n");
    }
