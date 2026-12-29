    {
        const uint32_t u=invoke(c,"steam_api.dll","SteamUtils",{},ARGC_CDECL);
        CHECK(u&&gm_valid(u,4));
        if(u&&gm_valid(u,4)){
            CHECK(invoke(c,"steam_api.dll","SteamUtils",{},ARGC_CDECL)==u);
            const uint32_t vt=rd32(u);
            CHECK(vt&&gm_valid(vt,104));
            if(vt&&gm_valid(vt,104)){
                const auto method=[&](unsigned slot,const char*name,std::initializer_list<uint32_t> args,uint8_t n){
                    CHECK(rd32(vt+4*slot)==imports_resolve("ssss.localutils",name));
                    c.r[R_ECX]=u;
                    return invoke(c,"ssss.localutils",name,args,n);
                };
                const uint32_t country=method(4,"GetIPCountry",{},0);
                CHECK(country&&gm_valid(country,1)&&rd8(country)==0);
                CHECK(method(9,"GetAppID",{},0)==348710u);
                CHECK(method(10,"SetOverlayNotificationPosition",{1},1)==0);
                CHECK(method(10,"SetOverlayNotificationPosition",{0xffffffffu},1)==0);
                const uint32_t lang=method(23,"GetSteamUILanguage",{},0);
                CHECK(lang&&gm_valid(lang,10)&&!memcmp(gm_ptr(lang),"brazilian",10));
                CHECK(method(17,"IsOverlayEnabled",{},0)==0);
                CHECK(method(18,"BOverlayNeedsPresent",{},0)==0);
                for(unsigned i=0;i<26;++i){
                    const bool supported=i==4||i==9||i==10||i==17||i==18||i==23;
                    CHECK(ssss_import_class(rd32(vt+4*i))==(supported?1:0));
                }
            }
        }
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamAPI_Init"))==0);
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamUser"))==0);
        CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamApps"))==0);
        fprintf(stderr,"SSSS_LOCAL_UTILS_ABI_TESTED\n");
    }
