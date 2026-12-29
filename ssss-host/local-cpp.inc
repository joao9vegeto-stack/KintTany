
// Shared new_handler state for scalar and array operator new; no guest
// pointer is invoked as a native function. Reset on guest arena generation.
static std::mutex ssss_new_mutex;
static uint64_t ssss_new_generation=~uint64_t(0);
static uint32_t ssss_new_handler=0;
static uint32_t ssss_new_exchange(uint32_t value,bool change){
    std::lock_guard<std::mutex> lock(ssss_new_mutex);
    uint64_t generation=mem_generation();
    if(generation!=ssss_new_generation){ssss_new_generation=generation;ssss_new_handler=0;}
    uint32_t old=ssss_new_handler;
    if(change)ssss_new_handler=value;
    return old;
}
static void ssss_set_new_handler(X86*c){
    uint32_t fn=arg(c,0);
    // The dispatcher validates an executable address when invoked, including
    // import trampolines. Do not narrow to the memory arena at registration.
    set_eax(c,ssss_new_exchange(fn,true));
}
static uint32_t ssss_allocate_with_handler(X86*c,uint32_t size){
    uint32_t p=heap_alloc(size,false);
    for(unsigned tries=0;!p&&tries<16;++tries){
        uint32_t fn=ssss_new_exchange(0,false);
        if(!fn)break;
        guest_call(c,fn);
        p=heap_alloc(size,false);
    }
    // The bounded retry is an explicit implementation limit. Existing
    // throwing/nothrow allocation policy is retained by the caller.
    return p;
}
template<bool Signed> static void ssss_wide_integer(X86*c){
    uint32_t value=arg(c,0),self=c->r[R_ECX],base=ssss_ostream_base(self);
    if(rd32(base+12)){set_eax(c,self);return;}
    uint32_t sb=rd32(base+56),tie=rd32(base+60);
    if(!sb){ssss_ios_apply_state(base,4,false);set_eax(c,self);return;}
    if(tie&&tie!=self)ssss_ostream_flush_impl(c,tie,ssss_ostream_base(tie));
    int64_t width=int64_t(rd64(base+32));wr64(base+32,0);
    if(width>65536){ssss_ios_apply_state(base,2,false);set_eax(c,self);return;}
    const auto text=ssss::num::integer(value,Signed,rd32(base+20),width>0?uint64_t(width):0,rd16(base+64));
    SsssStream<2> stream(sb);
    const uint32_t cs=rd32(sb+4);
    if(cs){range(cs,24);win32_call(c,"EnterCriticalSection",&cs,1);}
    bool failed=false;
    for(char16_t ch:text){
        if(stream.pos(true)&&stream.remaining(true)>0)ssss_stream_store<2>(stream.bump(true,1),ch);
        else{
            uint32_t arg0=ch;
            if((uint32_t(ssss_stream_virtual(c,sb,3,&arg0,1))&0xffff)==0xffff){failed=true;break;}
        }
    }
    if(!failed&&(rd32(base+20)&2)&&int32_t(ssss_stream_virtual(c,sb,13,nullptr,0))==-1)failed=true;
    if(cs)win32_call(c,"LeaveCriticalSection",&cs,1);
    if(failed)ssss_ios_apply_state(base,4,false);
    set_eax(c,self);
}
static void ssss_register_local_cpp(){
    ssss_stream_add("?set_new_handler@std@@YAP6AXXZP6AXXZ@Z",ARGC_CDECL,ssss_set_new_handler);
    ssss_stream_add("??6?$basic_ostream@_WU?$char_traits@_W@std@@@std@@QAEAAV01@I@Z",1,ssss_wide_integer<false>);
    ssss_stream_add("??6?$basic_ostream@_WU?$char_traits@_W@std@@@std@@QAEAAV01@H@Z",1,ssss_wide_integer<true>);
}
