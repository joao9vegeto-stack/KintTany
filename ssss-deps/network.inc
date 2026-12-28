// Windows AF_INET6 = 23, unlike Darwin or Linux; convert the family explicitly.
// These are pure local conversions, not an implementation of network services.
static int ssss_native_af(uint32_t af){return af==2?AF_INET:af==23?AF_INET6:0;}
static bool ssss_net_ptr(uint32_t p,uint64_t n){return p>=0x10000u&&n<=GUEST_SIZE&&uint64_t(p)+n<=GUEST_SIZE;}
static void ssss_inet_pton(X86*c){
    int af=ssss_native_af(arg(c,0));uint32_t s=arg(c,1),d=arg(c,2),n=af==AF_INET?4:16;
    if(!af){t_wsa_error=10047;set_eax(c,UINT32_MAX);return;}
    if(!ssss_net_ptr(s,1)||!ssss_net_ptr(d,n)){t_wsa_error=10014;set_eax(c,UINT32_MAX);return;}
    auto ip=gm_str(s,128);
    if(ip.size()>=128){set_eax(c,0);return;}
    unsigned char raw[16]{};
    int result=::inet_pton(af,ip.c_str(),raw);
    if(result==1)std::memcpy(gm_ptr(d),raw,n);
    if(result<0)t_wsa_error=10022;
    set_eax(c,uint32_t(result));
}
static void ssss_inet_ntop(X86*c){
    int af=ssss_native_af(arg(c,0));uint32_t s=arg(c,1),d=arg(c,2),cap=arg(c,3),n=af==AF_INET?4:16;
    if(!af){t_wsa_error=10047;set_eax(c,0);return;}
    if(!cap||!ssss_net_ptr(s,n)||!ssss_net_ptr(d,cap)){t_wsa_error=10014;set_eax(c,0);return;}
    char out[INET6_ADDRSTRLEN]{};
    if(!::inet_ntop(af,gm_ptr(s),out,sizeof out)||std::strlen(out)+1>cap){t_wsa_error=10022;set_eax(c,0);return;}
    std::memcpy(gm_ptr(d),out,std::strlen(out)+1);set_eax(c,d);
}
static void ssss_fd_isset(X86*c){
    uint32_t socket=arg(c,0),p=arg(c,1);
    if(!ssss_net_ptr(p,4)){t_wsa_error=10014;set_eax(c,0);return;}
    uint32_t n=rd32(p);
    if(n>64||!ssss_net_ptr(p,4ull+4ull*n)){t_wsa_error=10022;set_eax(c,0);return;}
    for(uint32_t i=0;i<n;++i)if(rd32(p+4+i*4)==socket){set_eax(c,1);return;}
    set_eax(c,0);
}
