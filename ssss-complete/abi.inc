
    // Callback registration never fabricates auth, ownership or async results.
    uint32_t cb=heap_alloc(64,true);CHECK(cb);
    if(cb){
        wr32(cb,cb+16);wr32(cb+16,IMAGE_BASE+0x1000);wr32(cb+20,IMAGE_BASE+0x1004);wr32(cb+24,IMAGE_BASE+0x1008);
        wr8(cb+4,2);
        invoke(c,"steam_api.dll","SteamAPI_RegisterCallback",{cb,304},ARGC_CDECL);
        CHECK(rd8(cb+4)==3&&rd32(cb+8)==304);
        invoke(c,"steam_api.dll","SteamAPI_RegisterCallback",{cb,305},ARGC_CDECL);
        CHECK(rd8(cb+4)==3&&rd32(cb+8)==305);
        invoke(c,"steam_api.dll","SteamAPI_RegisterCallResult",{cb,0x12345678,0xabcdef},ARGC_CDECL);
        invoke(c,"steam_api.dll","SteamAPI_RunCallbacks",{},ARGC_CDECL);
        CHECK(rd8(cb+4)==3&&rd32(cb+8)==305);
        invoke(c,"steam_api.dll","SteamAPI_UnregisterCallResult",{cb,0x12345678,0xabcdef},ARGC_CDECL);
        invoke(c,"steam_api.dll","SteamAPI_UnregisterCallback",{cb},ARGC_CDECL);
        CHECK(rd8(cb+4)==2&&rd32(cb+8)==305);
        heap_free(cb);
    }
    for(const auto&i:actual_imports){
        if(!strcmp(i.dll,"steam_api.dll")&&(!strcmp(i.name,"SteamAPI_Init")||!strcmp(i.name,"SteamApps")||!strcmp(i.name,"SteamUser")||!strcmp(i.name,"SteamClient")))
            CHECK(ssss_import_class(rd32(i.iat))==0);
    }
    // Actual x86 guest callback -> texture staging -> stored pixels.
    uint32_t gm=heap_alloc(256,true);auto*fd=com_new(K_D3D9DEVICE);CHECK(gm&&fd);
    if(gm&&fd){
        uint32_t dev=com_view(fd,IF_D3DDEVICE9),out=gm,code=gm+64,count=gm+128,dst=gm+144;
        uint32_t fn=imports_alloc_trampoline("ssss_test.dll","FillEvaluator",ssss_test_fill,4);
        CHECK(fn&&dev);
        ssss_test_fill_target=fn;ssss_test_fill_dispatches=0;
        CHECK(invoke(c,"d3dx9_43.dll","D3DXCreateTexture",{dev,2,2,1,0,21,1,out},8)==0);
        auto*t=com_this(rd32(out));CHECK(t);
        if(t){
            CHECK(invoke(c,"d3dx9_43.dll","D3DXFillTexture",{rd32(out),fn,count},3)==0&&rd32(count)==4);
            auto*s=com_get(t->surfaces[0]);CHECK(s&&s->blob.size()==16);
            if(s&&s->blob.size()==16){uint32_t pix[4];memcpy(pix,s->blob.data(),16);CHECK(pix[0]==0xff404000u&&pix[3]==0xffbfbf00u);}
            com_release(t);
        }
        wr32(count,0);
        CHECK(invoke(c,"d3dx9_43.dll","D3DXCreateCubeTexture",{dev,1,1,0,21,1,out},7)==0);
        t=com_this(rd32(out));CHECK(t);
        if(t){
            CHECK(invoke(c,"d3dx9_43.dll","D3DXFillCubeTexture",{rd32(out),fn,count},3)==0&&rd32(count)==6);
            CHECK(t->surfaces.size()==6);
            if(t->surfaces.size()==6){auto*s=com_get(t->surfaces[0]);uint32_t pixel=0;if(s&&s->blob.size()==4)memcpy(&pixel,s->blob.data(),4);CHECK(pixel==0xffff0000u);}
            com_release(t);
        }
        CHECK(ssss_test_fill_dispatches==10);
        ssss_test_fill_target=0;
        const uint32_t shader[]={0xfffe0300u,0x0200001fu,0x80000000u,0x900f0000u,0x0200001fu,0x80010005u,0x900f0001u,0x0000ffffu};
        memcpy(gm_ptr(code),shader,sizeof shader);
        CHECK(invoke(c,"d3dx9_43.dll","D3DXGetShaderInputSemantics",{code,0,count},3)==0&&rd32(count)==2);
        CHECK(invoke(c,"d3dx9_43.dll","D3DXGetShaderInputSemantics",{code,dst,count},3)==0&&rd32(dst)==0&&rd32(dst+4)==0&&rd32(dst+8)==5&&rd32(dst+12)==1);
        wr32(code,0);CHECK(invoke(c,"d3dx9_43.dll","D3DXGetShaderInputSemantics",{code,dst,count},3)!=0);
    }
    if(fd)com_release(fd);
    if(gm)heap_free(gm);
