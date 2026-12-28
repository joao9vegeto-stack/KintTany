// Secure open and locale-specific printf use the existing guest stream and
// bounded formatting implementation. Only C/1252 numeric punctuation supported.
static void ssss_fopen_s(X86*c){
    uint32_t out=arg(c,0),patharg=arg(c,1),modearg=arg(c,2);
    if(!out||!gm_valid(out,4)){set_errno(c,EINVAL_);set_eax(c,EINVAL_);return;}
    wr32(out,0);
    if(!patharg||!modearg){set_errno(c,EINVAL_);set_eax(c,EINVAL_);return;}
    const auto mode=read_units(modearg,false,32);
    if(mode.empty()||(mode[0]!='r'&&mode[0]!='w'&&mode[0]!='a')){set_errno(c,EINVAL_);set_eax(c,EINVAL_);return;}
    const bool plus=mode.find('+')!=Units::npos;
    int flags=plus?OS_O_RDWR:mode[0]=='r'?OS_O_RDONLY:OS_O_WRONLY;
    if(mode[0]!='r')flags|=OS_O_CREAT;
    if(mode[0]=='w')flags|=OS_O_TRUNC;
    uint32_t id=open_file(c,patharg,false,flags,mode.find('b')==Units::npos,mode[0]=='a');
    if(id==UINT32_MAX){uint32_t e=rd32(errno_address(c));set_eax(c,e?e:EACCES_);return;}
    wr32(out,stream_address(id));set_eax(c,0);
}
template<bool Wide,bool Bounded> static void ssss_locale_print(X86*c){
    const uint32_t dst=arg(c,0),cap=Bounded?arg(c,1):output_bound,fmt=arg(c,Bounded?2:1),
        loc=arg(c,Bounded?3:2),ap=arg(c,Bounded?4:3);
    if(loc&&!ssss_locale_supported(loc)){set_errno(c,EINVAL_);set_eax(c,UINT32_MAX);return;}
    const auto out=format(fmt,Args{ap},Wide);
    if(!dst){set_errno(c,EINVAL_);set_eax(c,UINT32_MAX);return;}
    uint32_t n=std::min<uint32_t>(out.size(),cap);
    range(dst,uint64_t(n)*(Wide?2:1));
    for(uint32_t i=0;i<n;++i)store(dst,i,out[i],Wide);
    if(n<cap)store(dst,n,0,Wide);
    set_eax(c,out.size()>cap?UINT32_MAX:uint32_t(out.size()));
}
