    {
        char directory[]="/tmp/ssss-save-abi-XXXXXX";
        CHECK(::mkdtemp(directory)!=nullptr);
        CHECK(::setenv("SSSS_LOCAL_SAVE_TEST_ROOT",directory,1)==0);
        uint32_t obj=invoke(c,"steam_api.dll","SteamRemoteStorage",{},ARGC_CDECL);
        uint32_t mem=heap_alloc(256,true);
        CHECK(obj&&mem);
        if(obj&&mem){
            const char* dll="ssss.localstorage";
            auto call=[&](unsigned slot,const char* name,std::initializer_list<uint32_t> args,uint8_t n){
                CHECK(rd32(rd32(obj)+4*slot)==imports_resolve(dll,name));
                c.r[R_ECX]=obj;return invoke(c,dll,name,args,n);
            };
            memcpy(gm_ptr(mem),"save.bin",9);wr32(mem+32,0x12345678);
            CHECK(call(15,"GetFileCount",{},0)==0);
            CHECK(call(17,"GetQuota",{mem+64,mem+68},2)==1&&rd32(mem+64)==64u*1024u*1024u);
            CHECK(call(0,"FileWrite",{mem,mem+32,4},3)==1);
            CHECK(call(15,"GetFileCount",{},0)==1);
            CHECK(call(1,"FileRead",{mem,mem+48,4},3)==4&&rd32(mem+48)==0x12345678);
            CHECK(call(10,"FileExists",{mem},1)==1);
            CHECK(call(12,"GetFileSize",{mem},1)==4);
            CHECK(call(18,"IsCloudEnabledForAccount",{},0)==0);
            CHECK(call(19,"IsCloudEnabledForApp",{},0)==0);
            CHECK(call(0,"FileWrite",{mem,0,4},3)==0);
            CHECK(call(17,"GetQuota",{0,mem+68},2)==0);
            memcpy(gm_ptr(mem+80),"../escape",10);
            CHECK(call(0,"FileWrite",{mem+80,mem+32,4},3)==0);
            CHECK(call(15,"GetFileCount",{},0)==1);
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
            CHECK(!heap_owns(obj));
            obj=invoke(c,"steam_api.dll","SteamRemoteStorage",{},ARGC_CDECL);
            CHECK(obj);
            if(obj)CHECK(call(1,"FileRead",{mem,mem+48,4},3)==4&&rd32(mem+48)==0x12345678);
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
            heap_free(mem);
        }
        ::unsetenv("SSSS_LOCAL_SAVE_TEST_ROOT");
        std::error_code ec;std::filesystem::remove_all(directory,ec);
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamAPI_Init"))==0);
        fprintf(stderr,"SSSS_LOCAL_STORAGE_ABI_TESTED: persistent local saves; cloud disabled\n");
    }
