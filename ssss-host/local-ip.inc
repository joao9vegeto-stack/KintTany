
// This virtual Windows runtime has no network transport. Expose its empty
// adapter table, not the host's real network addresses. Preserve the Win32
// byte-count negotiation and never manufacture an active network interface.
static void ssss_ip_table(X86*c){
    const uint32_t out=arg(c,0),length=arg(c,1);
    if(length<0x10000||!gm_valid(length,4)){
        set_eax(c,87);return;
    }
    const uint32_t supplied=rd32(length);wr32(length,4);
    if(!out||supplied<4){set_eax(c,122);return;}
    if(out<0x10000||!gm_valid(out,4)||out==length){set_eax(c,87);return;}
    wr32(out,0);set_eax(c,0);
}
