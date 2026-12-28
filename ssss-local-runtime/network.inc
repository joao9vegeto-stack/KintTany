// Windows x86 addrinfo and sockaddr layout. Only local/numeric resolution;
// no DNS, host network lookup, socket creation, or platform authentication.
// The result list is one guest-owned allocation and freed by its exact head.
static uint64_t ssss_addr_generation=~uint64_t(0);
static std::set<uint32_t> ssss_addr_lists;
static void ssss_addr_reset(){
    if(ssss_addr_generation!=mem_generation()){
        ssss_addr_lists.clear();ssss_addr_generation=mem_generation();
    }
}
static void ssss_addr_error(X86*c,uint32_t code){t_wsa_error=code;set_eax(c,code);}
static void ssss_getaddrinfo(X86*c){
    ssss_addr_reset();
    uint32_t node=arg(c,0),service=arg(c,1),hints=arg(c,2),out=arg(c,3);
    if(!ssss_net_ptr(out,4)){ssss_addr_error(c,10014);return;}
    wr32(out,0);
    if((node&&!ssss_net_ptr(node,1))||(service&&!ssss_net_ptr(service,1))||
       (hints&&!ssss_net_ptr(hints,32))){ssss_addr_error(c,10014);return;}
    if(!node&&!service){ssss_addr_error(c,11001);return;}
    uint32_t flags=0,family=0,type=0,proto=0;
    if(hints){
        flags=rd32(hints);family=rd32(hints+4);type=rd32(hints+8);proto=rd32(hints+12);
        if(rd32(hints+16)||rd32(hints+20)||rd32(hints+24)||rd32(hints+28)){ssss_addr_error(c,10022);return;}
    }
    if(flags&~15u){ssss_addr_error(c,10022);return;}
    if(family!=0&&family!=2&&family!=23){ssss_addr_error(c,10047);return;}
    if(type>2||(proto!=0&&proto!=6&&proto!=17)||(type==1&&proto==17)||(type==2&&proto==6)){
        ssss_addr_error(c,10044);return;
    }
    std::string host=node?gm_str(node,128):"",svc=service?gm_str(service,32):"";
    if((node&&host.empty())||host.size()>=128||svc.size()>=32||(service&&svc.empty())){
        ssss_addr_error(c,11001);return;
    }
    uint32_t port=0;
    for(char ch:svc){
        if(ch<'0'||ch>'9'){ssss_addr_error(c,10109);return;}
        port=port*10+uint32_t(ch-'0');if(port>65535){ssss_addr_error(c,10109);return;}
    }
    if(!node&&(flags&4)){ssss_addr_error(c,11001);return;}
    if(!node&&(flags&2)){ssss_addr_error(c,10022);return;}
    struct Addr{uint32_t family;uint8_t raw[16];};
    std::vector<Addr> addresses;
    for(uint32_t af:{2u,23u}){
        if(family&&family!=af)continue;
        Addr a{};a.family=af;
        if(!node||(!(flags&4)&&host=="localhost")){
            if(node||!(flags&1)){
                if(af==2){a.raw[0]=127;a.raw[3]=1;}else a.raw[15]=1;
            }
        }else if(::inet_pton(af==2?AF_INET:AF_INET6,host.c_str(),a.raw)!=1)continue;
        addresses.push_back(a);
    }
    if(addresses.empty()){ssss_addr_error(c,flags&4?11001:10050);return;}
    std::vector<uint32_t> types;
    if((!type||type==1)&&(!proto||proto==6))types.push_back(1);
    if((!type||type==2)&&(!proto||proto==17))types.push_back(2);
    uint32_t n=uint32_t(addresses.size()*types.size());
    if(!n||ssss_addr_lists.size()>=4096){ssss_addr_error(c,10055);return;}
    // 32-byte addrinfo + 28-byte maximum sockaddr, 4-byte alignment.
    uint32_t p=heap_alloc(n*64+128,true);
    if(!p){ssss_addr_error(c,10055);return;}
    uint32_t i=0;
    for(const auto&a:addresses)for(uint32_t t:types){
        uint32_t entry=p+i*64,sa=entry+32;
        wr32(entry,flags);wr32(entry+4,a.family);wr32(entry+8,t);wr32(entry+12,t==1?6:17);
        wr32(entry+16,a.family==2?16:28);wr32(entry+24,sa);
        wr32(entry+28,i+1<n?entry+64:0);
        wr16(sa,a.family);wr8(sa+2,port>>8);wr8(sa+3,port&255);
        memcpy(gm_ptr(sa+(a.family==2?4:8)),a.raw,a.family==2?4:16);
        if(i==0&&(flags&2)&&node){
            uint32_t canon=p+n*64;memcpy(gm_ptr(canon),host.c_str(),host.size()+1);wr32(entry+20,canon);
        }
        ++i;
    }
    ssss_addr_lists.insert(p);wr32(out,p);t_wsa_error=0;set_eax(c,0);
}
static void ssss_freeaddrinfo(X86*c){
    ssss_addr_reset();uint32_t p=arg(c,0);
    if(!p)return;
    if(!ssss_addr_lists.erase(p)||!heap_owns(p)){
        fprintf(stderr,"[offline-net] rejected invalid addrinfo list\n");t_wsa_error=10014;return;
    }
    heap_free(p);
}
