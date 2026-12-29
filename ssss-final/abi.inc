
    const char*kn="kernel32.dll";uint32_t pid=invoke(c,kn,"GetCurrentProcessId",{},0);CHECK(pid==1);
    uint32_t ph=invoke(c,kn,"OpenProcess",{0x00100400u,0,pid},3);CHECK(ph&&ph!=UINT32_MAX);
    if(ph){CHECK(invoke(c,kn,"WaitForSingleObject",{ph,0},2)==258);CHECK(invoke(c,kn,"CloseHandle",{ph},1)==1);CHECK(invoke(c,kn,"CloseHandle",{ph},1)==0);}
    ph=invoke(c,kn,"OpenProcess",{0x400,0,pid},3);CHECK(ph);
    if(ph){CHECK(invoke(c,kn,"WaitForSingleObject",{ph,0},2)==UINT32_MAX);CHECK(invoke(c,kn,"GetLastError",{},0)==5);invoke(c,kn,"CloseHandle",{ph},1);}
    CHECK(invoke(c,kn,"OpenProcess",{0x400,0,0},3)==0);CHECK(invoke(c,kn,"GetLastError",{},0)==87);
    CHECK(invoke(c,kn,"OpenProcess",{0x20,0,pid},3)==0);CHECK(invoke(c,kn,"GetLastError",{},0)==5);
    CHECK(invoke(c,kn,"SetThreadExecutionState",{0x80000003u},1)==0x80000000u);
    CHECK(invoke(c,kn,"SetThreadExecutionState",{1},1)==0x80000003u);
    CHECK(invoke(c,kn,"SetThreadExecutionState",{0x40},1)==0);
    CHECK(invoke(c,kn,"SetThreadExecutionState",{0x80000000u},1)==0x80000003u);
    uint32_t rr=heap_alloc(512,true);CHECK(rr);
    if(rr){
        ssss_proxy_obj=rr;ssss_security_obj=rr+4;wr32(rr,rr+16);wr32(rr+4,rr+48);
        ssss_qi_target=imports_alloc_trampoline("ssss_test.dll","ProxyQI",ssss_audit_qi,3);
        ssss_set_target=imports_alloc_trampoline("ssss_test.dll","ProxySet",ssss_audit_set,9);
        ssss_release_target=imports_alloc_trampoline("ssss_test.dll","ProxyRelease",ssss_audit_release,1);
        wr32(rr+16,ssss_qi_target);wr32(rr+56,ssss_release_target);wr32(rr+64,ssss_set_target);
        ssss_qi_mode=0;ssss_com_calls=0;
        CHECK(invoke(c,"ole32.dll","CoSetProxyBlanket",{0,0,0,0,0,0,0,0},8)==0x80004003u);
        CHECK(invoke(c,"ole32.dll","CoSetProxyBlanket",{rr,12,13,14,15,16,17,18},8)==0x80004002u&&ssss_com_calls==1);
        ssss_qi_mode=1;ssss_com_calls=0;
        CHECK(invoke(c,"ole32.dll","CoSetProxyBlanket",{rr,12,13,14,15,16,17,18},8)==0x80070005u&&ssss_com_calls==3);
        ssss_qi_target=ssss_set_target=ssss_release_target=0;
        memset(gm_ptr(rr),0,512);
        uint32_t obj=rr,tab=rr+16,col=rr+32,hier=rr+56,arr=rr+80,d=rr+96,base=rr+128,td=rr+160,tb=rr+200,other=rr+240;
        wr32(obj,tab);wr32(tab-4,col);wr32(col+12,td);wr32(col+16,hier);
        wr32(hier+8,2);wr32(hier+12,arr);wr32(arr,d);wr32(arr+4,base);
        wr32(d,td);wr32(d+4,1);wr32(d+12,UINT32_MAX);wr32(base,tb);wr32(base+12,UINT32_MAX);
        memcpy(gm_ptr(td+8),".?AVDerived@@",14);memcpy(gm_ptr(tb+8),".?AVBase@@",11);memcpy(gm_ptr(other+8),".?AVOther@@",12);
        CHECK(invoke(c,crt,"__RTDynamicCast",{obj,0,td,tb,0},ARGC_CDECL)==obj);
        CHECK(invoke(c,crt,"__RTDynamicCast",{obj,0,tb,td,0},ARGC_CDECL)==obj);
        CHECK(invoke(c,crt,"__RTDynamicCast",{obj,0,tb,other,0},ARGC_CDECL)==0);
        CHECK(invoke(c,crt,"__RTDynamicCast",{0,0,td,tb,0},ARGC_CDECL)==0);
        wr32(base+20,4);CHECK(invoke(c,crt,"__RTDynamicCast",{obj,0,td,tb,0},ARGC_CDECL)==0);
        heap_free(rr);
    }
    for(const auto&i:actual_imports){
        if(!strcmp(i.dll,"msvcr100.dll")&&(!strcmp(i.name,"_CxxThrowException")||!strcmp(i.name,"__CxxFrameHandler3")))CHECK(ssss_import_class(rd32(i.iat))==1);
    }
