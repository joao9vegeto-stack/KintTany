// VC10 x86 basic_streambuf<char/wchar_t> layout from Wine 11.0 msvcp90.h.
// Vptr 0, mutex pointer 4, rbuf/wbuf 8/12, indirect bases 16/20,
// rpos/wpos 24/28, indirect positions 32/36, counts 40/44,
// indirect counts 48/52, locale pointer 56. No VC8 substitution.
// Laboratory: the C++ locale, RTTI, and stream constructors remain separate.
template<unsigned U> struct SsssStream{
    uint32_t obj;
    explicit SsssStream(uint32_t p):obj(p){range(p,60);}
    uint32_t cell(unsigned offset)const{uint32_t p=rd32(obj+offset);range(p,4);return p;}
    uint32_t base(bool put)const{return rd32(cell(put?20:16));}
    uint32_t pos(bool put)const{return rd32(cell(put?36:32));}
    int32_t remaining(bool put)const{return int32_t(rd32(cell(put?52:48)));}
    uint32_t end(bool put)const{
        int32_t n=remaining(put);uint32_t p=pos(put);
        if(n<0||uint64_t(p)+uint64_t(n)*U>GUEST_SIZE)fail("VC10 invalid buffer count",obj);
        return p+uint32_t(n)*U;
    }
    uint32_t bump(bool put,int32_t n){
        uint32_t p=pos(put),b=base(put),e=end(put);
        int64_t next=int64_t(p)+int64_t(n)*U;
        if(next<b||next>e)fail("VC10 stream pointer out of range",p);
        wr32(cell(put?36:32),uint32_t(next));
        wr32(cell(put?52:48),uint32_t((e-next)/U));return p;
    }
    void set(bool put,uint32_t b,uint32_t p,uint32_t e){
        if(b>p||p>e||e>GUEST_SIZE||(p-b)%U||(e-p)%U)fail("VC10 stream range",obj);
        wr32(obj+(put?12:8),b);wr32(obj+(put?28:24),p);wr32(obj+(put?44:40),(e-p)/U);
    }
};
template<unsigned U,unsigned K> static void ssss_stream_ptr(X86*c){
    SsssStream<U>s(c->r[R_ECX]);constexpr bool put=K>=3;constexpr unsigned q=K%3;
    set_eax(c,q==0?s.base(put):q==1?s.pos(put):s.end(put));
}
template<unsigned U,bool Put,bool Three=true> static void ssss_stream_set(X86*c){
    SsssStream<U>s(c->r[R_ECX]);uint32_t b=arg(c,0),p=Three?arg(c,1):b,e=arg(c,Three?2:1);
    s.set(Put,b,p,e);
}
template<unsigned U,bool Put> static void ssss_stream_bump(X86*c){
    SsssStream<U>s(c->r[R_ECX]);s.bump(Put,int32_t(arg(c,0)));
}
template<unsigned U> static void ssss_stream_pninc(X86*c){
    SsssStream<U>s(c->r[R_ECX]);set_eax(c,s.bump(true,1));
}
template<unsigned U> static uint32_t ssss_stream_eof(){return U==1?UINT32_MAX:0xffff;}
static uint64_t ssss_stream_virtual(X86*c,uint32_t obj,unsigned slot,const uint32_t*args,int count){
    range(obj,4);uint32_t vt=rd32(obj);range(vt,4*(slot+1));uint32_t fn=rd32(vt+slot*4);
    if(!fn)fail("missing VC10 stream virtual target",obj);
    // guest_call owns x86 call frame and restores ESP. Explicit receiver in ECX.
    uint32_t saved=c->r[R_ECX];c->r[R_ECX]=obj;
    uint32_t lo=guest_call(c,fn,args,count),hi=c->r[R_EDX];c->r[R_ECX]=saved;
    return uint64_t(lo)|(uint64_t(hi)<<32);
}
template<unsigned U> static uint32_t ssss_stream_char(SsssStream<U>&s,uint32_t p){
    range(p,U);return U==1?rd8(p):rd16(p);
}
template<unsigned U> static void ssss_stream_store(uint32_t p,uint32_t ch){
    range(p,U);if(U==1)wr8(p,ch);else wr16(p,ch);
}
template<unsigned U> static void ssss_stream_sputc(X86*c){
    SsssStream<U>s(c->r[R_ECX]);uint32_t ch=arg(c,0)&(U==1?255:65535);
    if(s.pos(true)&&s.remaining(true)>0){ssss_stream_store<U>(s.bump(true,1),ch);set_eax(c,ch);}
    else set_eax(c,uint32_t(ssss_stream_virtual(c,s.obj,3,&ch,1))&(U==1?UINT32_MAX:65535));
}
template<unsigned U> static void ssss_stream_sputn(X86*c){
    uint32_t args[]={arg(c,0),arg(c,1),arg(c,2)};
    set_eax64(c,ssss_stream_virtual(c,c->r[R_ECX],9,args,3));
}
template<unsigned U,bool Put> static void ssss_stream_xsn(X86*c){
    SsssStream<U>s(c->r[R_ECX]);uint32_t p=arg(c,0);
    int64_t total=int64_t(uint64_t(arg(c,1))|(uint64_t(arg(c,2))<<32));
    if(total<=0){set_eax64(c,0);return;}
    if(uint64_t(total)>GUEST_SIZE/U)fail("VC10 stream transfer length",p);
    range(p,uint64_t(total)*U);uint32_t done=0;
    while(done<uint64_t(total)){
        int32_t avail=s.pos(Put)?s.remaining(Put):0;
        if(avail>0){
            uint32_t n=std::min<uint64_t>(uint32_t(avail),uint64_t(total)-done);
            uint32_t x=s.bump(Put,n);range(x,uint64_t(n)*U);
            if(Put)std::memmove(gm_ptr(x),gm_ptr(p+done*U),size_t(n)*U);
            else std::memmove(gm_ptr(p+done*U),gm_ptr(x),size_t(n)*U);
            done+=n;
        }else{
            uint32_t ch=0;
            if(Put){ch=ssss_stream_char<U>(s,p+done*U);ch=uint32_t(ssss_stream_virtual(c,s.obj,3,&ch,1));}
            else ch=uint32_t(ssss_stream_virtual(c,s.obj,7,nullptr,0));
            if((ch&(U==1?UINT32_MAX:65535))==ssss_stream_eof<U>())break;
            if(!Put)ssss_stream_store<U>(p+done*U,ch);
            ++done;
        }
    }
    set_eax64(c,done);
}
template<unsigned U> static void ssss_stream_uflow(X86*c){
    SsssStream<U>s(c->r[R_ECX]);
    if(s.pos(false)&&s.remaining(false)>0){set_eax(c,ssss_stream_char<U>(s,s.bump(false,1)));return;}
    uint32_t ch=uint32_t(ssss_stream_virtual(c,s.obj,6,nullptr,0))&(U==1?UINT32_MAX:65535);
    if(ch!=ssss_stream_eof<U>()&&s.pos(false)&&s.remaining(false)>0)s.bump(false,1);
    set_eax(c,ch);
}
// Actual default base-class semantics: no external buffer or pending I/O.
static void ssss_stream_showmany(X86*c){set_eax64(c,0);}
static void ssss_stream_sync(X86*c){set_eax(c,0);}
static void ssss_stream_setbuf(X86*c){set_eax(c,c->r[R_ECX]);}
static void ssss_stream_imbue(X86*c){(void)c;}
template<bool Lock> static void ssss_stream_mutex(X86*c){
    uint32_t obj=c->r[R_ECX];range(obj,60);uint32_t cs=rd32(obj+4);range(cs,24);
    win32_call(c,Lock?"EnterCriticalSection":"LeaveCriticalSection",&cs,1);
}
template<unsigned K> static void ssss_ios_query(X86*c){
    uint32_t p=c->r[R_ECX];range(p,56);
    if(K==0)set_eax(c,rd32(p+12));
    else if(K==1)set_eax(c,rd32(p+12)==0);
    else if(K==2)set_eax(c,rd32(p+20));
    else if(K==3)set_eax64(c,rd64(p+32));
}
static void ssss_ios_setf(X86*c){
    uint32_t p=c->r[R_ECX];range(p,56);uint32_t old=rd32(p+20);
    wr32(p+20,old|(arg(c,0)&0xffff));set_eax(c,old);
}
static void ssss_ios_width(X86*c){
    uint32_t p=c->r[R_ECX];range(p,56);uint64_t old=rd64(p+32);
    wr64(p+32,uint64_t(arg(c,0))|(uint64_t(arg(c,1))<<32));set_eax64(c,old);
}
static void ssss_stream_add(const std::string&n,uint8_t args,void(*fn)(X86*)){
    // Keep symbol-name storage alive: registry stores a pointer.
    static std::deque<std::string> names;names.push_back(n);
    ImportShim shim{"msvcp100.dll",names.back().c_str(),args,fn};imports_register(&shim,1);
}
template<unsigned U> static void ssss_register_streams(){
    std::string t=U==1?"D":"_W",ptr=U==1?"PAD":"PA_W",cptr=U==1?"PBD":"PB_W",
        ret=U==1?"H":"G",cls="?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@std@@";
    auto add=[&](const char*n,const std::string&sig,uint8_t argc,void(*fn)(X86*)){ssss_stream_add("?"+std::string(n)+"@"+cls+sig,argc,fn);};
    add("eback","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,0>);
    add("gptr","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,1>);
    add("egptr","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,2>);
    add("pbase","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,3>);
    add("pptr","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,4>);
    add("epptr","IBE"+ptr+"XZ",0,ssss_stream_ptr<U,5>);
    add("setp","IAEX"+ptr+"00@Z",3,ssss_stream_set<U,true,true>);
    add("setp","IAEX"+ptr+"0@Z",2,ssss_stream_set<U,true,false>);
    add("setg","IAEX"+ptr+"00@Z",3,ssss_stream_set<U,false,true>);
    add("pbump","IAEXH@Z",1,ssss_stream_bump<U,true>);
    add("gbump","IAEXH@Z",1,ssss_stream_bump<U,false>);
    add("_Pninc","IAE"+ptr+"XZ",0,ssss_stream_pninc<U>);
    add("sputc","QAE"+ret+t+"@Z",1,ssss_stream_sputc<U>);
    add("sputn","QAE_J"+cptr+"_J@Z",3,ssss_stream_sputn<U>);
    add("xsputn","MAE_J"+cptr+"_J@Z",3,ssss_stream_xsn<U,true>);
    add("xsgetn","MAE_J"+ptr+"_J@Z",3,ssss_stream_xsn<U,false>);
    add("uflow","MAE"+ret+"XZ",0,ssss_stream_uflow<U>);
    add("showmanyc","MAE_JXZ",0,ssss_stream_showmany);
    add("sync","MAEHXZ",0,ssss_stream_sync);
    add("setbuf","MAEPAV12@"+ptr+"_J@Z",3,ssss_stream_setbuf);
    add("imbue","MAEXABVlocale@2@@Z",1,ssss_stream_imbue);
    add("_Lock","UAEXXZ",0,ssss_stream_mutex<true>);
    add("_Unlock","UAEXXZ",0,ssss_stream_mutex<false>);
}
static void ssss_register_stream_lab(){
    ssss_register_streams<1>();ssss_register_streams<2>();
    ssss_stream_add("?rdstate@ios_base@std@@QBEHXZ",0,ssss_ios_query<0>);
    ssss_stream_add("?good@ios_base@std@@QBE_NXZ",0,ssss_ios_query<1>);
    ssss_stream_add("?flags@ios_base@std@@QBEHXZ",0,ssss_ios_query<2>);
    ssss_stream_add("?width@ios_base@std@@QBE_JXZ",0,ssss_ios_query<3>);
    ssss_stream_add("?setf@ios_base@std@@QAEHH@Z",1,ssss_ios_setf);
    ssss_stream_add("?width@ios_base@std@@QAE_J_J@Z",2,ssss_ios_width);
}
