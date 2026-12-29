
static uint32_t ssss_qi_target=0,ssss_set_target=0,ssss_release_target=0;
static uint32_t ssss_qi_mode=0,ssss_security_obj=0,ssss_proxy_obj=0,ssss_com_calls=0;
static void ssss_audit_qi(X86*c){
    ++ssss_com_calls;const uint8_t iid[]={0x3d,1,0,0,0,0,0,0,0xc0,0,0,0,0,0,0,0x46};
    CHECK(arg(c,0)==ssss_proxy_obj&&!memcmp(gm_ptr(arg(c,1)),iid,16));
    if(!ssss_qi_mode){set_eax(c,0x80004002u);return;}
    wr32(arg(c,2),ssss_security_obj);set_eax(c,0);
}
static void ssss_audit_set(X86*c){
    ++ssss_com_calls;CHECK(arg(c,0)==ssss_security_obj&&arg(c,1)==ssss_proxy_obj);
    for(unsigned i=2;i<9;++i)CHECK(arg(c,i)==i+10);
    set_eax(c,0x80070005u);
}
static void ssss_audit_release(X86*c){++ssss_com_calls;CHECK(arg(c,0)==ssss_security_obj);set_eax(c,1);}
