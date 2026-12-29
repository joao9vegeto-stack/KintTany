// Query actual guest IClientSecurity, forward all arguments and Release.
static uint32_t ssss_com_slot(uint32_t p,unsigned slot){
    if(p<0x10000u||!gm_valid(p,4))return 0;
    uint32_t v=rd32(p);
    return v>=0x10000u&&gm_valid(v,4*(slot+1))?rd32(v+4*slot):0;
}
static void ssss_proxy_blanket(X86*c){
    uint32_t obj=arg(c,0),qi=ssss_com_slot(obj,0);
    if(!qi){set_eax(c,0x80004003u);return;}
    const uint8_t iid[16]={0x3d,1,0,0,0,0,0,0,0xc0,0,0,0,0,0,0,0x46};
    uint32_t tmp=heap_alloc(20,true);if(!tmp){set_eax(c,0x8007000eu);return;}
    memcpy(gm_ptr(tmp),iid,16);
    uint32_t args[]={obj,tmp,tmp+16};
    uint32_t forward[]={0u,obj,arg(c,1),arg(c,2),arg(c,3),arg(c,4),arg(c,5),arg(c,6),arg(c,7)};
    uint32_t hr=guest_call(c,qi,args,3),sec=rd32(tmp+16);heap_free(tmp);
    if(hr&0x80000000u){set_eax(c,hr);return;}
    uint32_t release=ssss_com_slot(sec,2),set=ssss_com_slot(sec,4);
    if(!release){set_eax(c,0x80004003u);return;}
    if(!set)hr=0x80004002u;
    else{forward[0]=sec;hr=guest_call(c,set,forward,9);}
    guest_call(c,release,&sec,1);set_eax(c,hr);
}
