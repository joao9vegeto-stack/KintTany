    {
        uint32_t f=invoke(c,"steam_api.dll","SteamFriends",{},ARGC_CDECL);
        CHECK(f&&gm_valid(f,4));
        if(f&&gm_valid(f,4)){
            CHECK(invoke(c,"steam_api.dll","SteamFriends",{},ARGC_CDECL)==f);
            uint32_t vt=rd32(f);
            CHECK(gm_valid(vt,256));
            auto call=[&](unsigned slot,const char*name,std::initializer_list<uint32_t> args,uint8_t n){
                CHECK(rd32(vt+4*slot)==imports_resolve("ssss.localsocial",name));
                c.r[R_ECX]=f;
                return invoke(c,"ssss.localsocial",name,args,n);
            };
            uint32_t name=call(0,"GetPersonaName",{},0);
            CHECK(name&&gm_valid(name,1)&&rd8(name)==0);
            CHECK(call(7,"GetFriendPersonaName",{0xffffffffu,0xffffffffu},2)==name);
            CHECK(call(20,"IsUserInSource",{1,2,3,4},4)==0);
            CHECK(call(23,"ActivateGameOverlayToUser",{0,0,0},3)==0);
            CHECK(call(27,"ActivateGameOverlayInviteDialog",{0,0},2)==0);
            for(unsigned i=0;i<64;++i){
                bool supported=i==0||i==7||i==20||i==23||i==27;
                CHECK(ssss_import_class(rd32(vt+4*i))==(supported?1:0));
            }
            invoke(c,"steam_api.dll","SteamAPI_Shutdown",{},ARGC_CDECL);
            CHECK(!heap_owns(f));
        }
        for(const char* n:{"SteamAPI_Init","SteamUser","SteamApps","SteamClient",
                           "SteamUserStats","SteamMatchmaking","SteamNetworking","SteamRemoteStorage"})
            CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll",n))==0);
        fprintf(stderr,"SSSS_LOCAL_SOCIAL_ABI_TESTED: no identity, membership, overlay or authorization\n");
    }
