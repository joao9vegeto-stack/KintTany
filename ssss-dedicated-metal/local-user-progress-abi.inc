    {
        char directory[]="/tmp/ssss-progress-abi-XXXXXX";CHECK(::mkdtemp(directory)!=nullptr);
        CHECK(::setenv("SSSS_LOCAL_PROGRESS_TEST_ROOT",directory,1)==0);
        uint32_t user=invoke(c,"steam_api.dll","SteamUser",{},ARGC_CDECL);
        uint32_t stats=invoke(c,"steam_api.dll","SteamUserStats",{},ARGC_CDECL);
        uint32_t mem=heap_alloc(256,true);CHECK(user&&stats&&mem);
        if(user&&stats&&mem){
            auto call=[&](uint32_t obj,const char*dll,unsigned slot,const char*name,std::initializer_list<uint32_t>args,uint8_t n){
                CHECK(rd32(rd32(obj)+4*slot)==imports_resolve(dll,name));c.r[R_ECX]=obj;return invoke(c,dll,name,args,n);
            };
            const char*u="ssss.localuser",*s="ssss.localstats";
            CHECK(call(user,u,1,"BLoggedOn",{},0)==0);CHECK(call(user,u,0,"GetHSteamUser",{},0)==0);
            wr32(mem,0xdeadbeef);wr32(mem+4,0xdeadbeef);
            CHECK(call(user,u,2,"GetSteamID",{mem},1)==mem&&rd32(mem)==0&&rd32(mem+4)==0);
            CHECK(call(user,u,2,"GetSteamID",{0},1)==0);
            wr8(mem,42);CHECK(call(user,u,6,"GetUserDataFolder",{mem,16},2)==0&&rd8(mem)==0);
            CHECK(ssss_import_class(rd32(rd32(user)+13*4))==0);
            CHECK(call(stats,s,0,"RequestCurrentStats",{},0)==0);
            memcpy(gm_ptr(mem),"score",6);
            CHECK(call(stats,s,4,"SetStatInt",{mem,42},2)==1);
            CHECK(call(stats,s,2,"GetStatInt",{mem,mem+32},2)==1&&rd32(mem+32)==42);
            CHECK(call(stats,s,1,"GetStatFloat",{mem,mem+32},2)==0);
            memcpy(gm_ptr(mem+64),"ratio",6);
            CHECK(call(stats,s,3,"SetStatFloat",{mem+64,0x3fc00000},2)==1);
            CHECK(call(stats,s,1,"GetStatFloat",{mem+64,mem+36},2)==1&&rd32(mem+36)==0x3fc00000);
            CHECK(call(stats,s,3,"SetStatFloat",{mem+64,0x7f800000},2)==0);
            memcpy(gm_ptr(mem+128),"chapter",8);
            CHECK(call(stats,s,7,"SetAchievement",{mem+128},1)==1);
            wr32(mem+40,0xaaaaaaaa);
            CHECK(call(stats,s,6,"GetAchievement",{mem+128,mem+40},2)==1&&rd32(mem+40)==0xaaaaaa01);
            CHECK(call(stats,s,10,"StoreStats",{},0)==1);
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
            CHECK(!heap_owns(user)&&!heap_owns(stats));
            stats=invoke(c,"steam_api.dll","SteamUserStats",{},ARGC_CDECL);CHECK(stats);
            if(stats){
                CHECK(call(stats,s,2,"GetStatInt",{mem,mem+32},2)==1&&rd32(mem+32)==42);
                CHECK(call(stats,s,8,"ClearAchievement",{mem+128},1)==1);
                CHECK(call(stats,s,10,"StoreStats",{},0)==1);
            }
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);heap_free(mem);
        }
        ::unsetenv("SSSS_LOCAL_PROGRESS_TEST_ROOT");std::error_code ec;std::filesystem::remove_all(directory,ec);
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamAPI_Init"))==0);
        fprintf(stderr,"SSSS_LOCAL_USER_PROGRESS_ABI_TESTED: invalid identity, persistent local stats, no provider\n");
    }
    {
        // The original optional-content loop calls slot 7 with one 32-bit app ID.
        // An absent provider must never expose DLC or report ownership.
        uint32_t obj=invoke(c,"steam_api.dll","SteamApps",{},ARGC_CDECL);
        CHECK(obj&&gm_valid(obj,4));
        if(obj&&gm_valid(obj,4)){
            CHECK(invoke(c,"steam_api.dll","SteamApps",{},ARGC_CDECL)==obj);
            uint32_t vt=rd32(obj);CHECK(gm_valid(vt,64*4));
            if(gm_valid(vt,64*4)){
                for(unsigned i=0;i<64;++i)CHECK(ssss_import_class(rd32(vt+4*i))==(i==7?1:0));
                CHECK(rd32(vt+28)==imports_resolve("ssss.localapps","BIsDlcInstalled"));
                for(uint32_t id:{0u,392170u,392171u,UINT32_MAX}){
                    c.r[R_ECX]=obj;CHECK(invoke(c,"ssss.localapps","BIsDlcInstalled",{id},1)==0);
                }
            }
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
            CHECK(!heap_owns(obj));
        }
        obj=invoke(c,"steam_api.dll","SteamApps",{},ARGC_CDECL);CHECK(obj);
        if(obj){c.r[R_ECX]=obj;CHECK(invoke(c,"ssss.localapps","BIsDlcInstalled",{392170u},1)==0);}
        invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamAPI_Init"))==0);
        fprintf(stderr,"SSSS_LOCAL_APPS_ABI_TESTED: DLC unavailable, ownership and license not provided\n");
    }
