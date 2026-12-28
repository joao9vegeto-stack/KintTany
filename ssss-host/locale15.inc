// VC10 x86 CRT locale and path compatibility. Guest addresses only.
// Reference: Wine 11.0 include/msvcrt/corecrt.h and locale.c.
// Supported locale families are C and single-byte English/1252. Other
// locales fail explicitly; no fabricated full locale or host pointer.
static uint64_t ssss_loc_gen=~uint64_t(0);
static std::map<uint32_t,bool> ssss_locales;
static void ssss_loc_reset(){
    if(ssss_loc_gen!=mem_generation()){ssss_loc_gen=mem_generation();ssss_locales.clear();}
}
static constexpr uint16_t ssss_1252[]={0x20ac,0x81,0x201a,0x192,0x201e,0x2026,0x2020,0x2021,0x2c6,0x2030,0x160,0x2039,0x152,0x8d,0x17d,0x8f,0x90,0x2018,0x2019,0x201c,0x201d,0x2022,0x2013,0x2014,0x2dc,0x2122,0x161,0x203a,0x153,0x9d,0x17e,0x178};
static uint16_t ssss_decode_byte(uint8_t x,bool cp){return cp&&x>=0x80&&x<0xa0?ssss_1252[x-0x80]:x;}
static int ssss_encode_unit(uint16_t x,bool cp){
    if(!cp)return x<=255?x:-1;
    if(x<0x80||(x>=0xa0&&x<=255))return x;
    for(unsigned i=0;i<32;++i)if(ssss_1252[i]==x)return 0x80+i;
    return -1;
}
static bool ssss_locale_name(std::string n,bool &cp){
    for(char &ch:n)if(ch>='A'&&ch<='Z')ch+=32;
    if(n=="c"||n=="posix"){cp=false;return true;}
    cp=true;
    return n.empty()||n==".1252"||n=="english"||n=="english_united states"||n=="english_united states.1252"||n=="en-us"||n=="en_us"||n=="en-us.1252"||n=="english_usa.1252";
}
static uint32_t ssss_make_locale(X86*c,bool cp){
    ssss_loc_reset();
    // One owned allocation: 8-byte locale_t, 216-byte VC10 locinfo,
    // 544-byte mbcinfo, classification, case maps, lconv, names.
    uint32_t p=heap_alloc(4096,true);
    if(!p){set_errno(c,ENOMEM_);return 0;}
    uint32_t li=p+16,mb=p+240,ct=p+800,lo=p+1320,up=p+1576,lc=p+1840,
        name=p+2000,wname=p+2080,empty=p+2240,dot=p+2244,wempty=p+2250,wdot=p+2254,
        ref=p+2260;
    wr32(p,li);wr32(p+4,mb);
    wr32(li,1);wr32(li+4,cp?1252:0);wr32(li+8,cp?1252:0);
    const char*n=cp?"English_United States.1252":"C";
    std::memcpy(gm_ptr(name),n,std::strlen(n)+1);
    for(size_t i=0;i<std::strlen(n);++i)wr16(wname+2*i,uint8_t(n[i]));
    for(unsigned i=0;i<6;++i){
        wr32(li+12+4*i,cp?0x409:0);
        wr16(li+36+6*i,cp?0x409:0);wr16(li+38+6*i,cp?0x409:0);wr16(li+40+6*i,cp?1252:0);
        wr32(li+72+16*i,name);wr32(li+76+16*i,wname);wr32(li+80+16*i,ref);wr32(li+84+16*i,ref);
    }
    wr32(li+168,cp?0:1);wr32(li+172,1);wr32(li+176,ref);wr32(li+180,ref);
    wr32(li+184,ref);wr32(li+188,lc);wr32(li+192,ref);wr32(li+196,ct);wr32(li+200,ct+2);
    wr32(li+204,lo);wr32(li+208,up);wr32(ref,1);
    // lc_time_curr stays null: time-format locale objects are not exposed by
    // the supported _l functions here. Do not alias time-dependent functions.
    wr32(mb,1);wr32(mb+4,cp?1252:0);wr32(mb+8,0);wr32(mb+12,cp?0x409:0);
    bool previous=extended;extended=cp;
    for(unsigned i=0;i<256;++i){
        uint32_t ch=ssss_decode_byte(uint8_t(i),cp);
        wr16(ct+2+2*i,classify(ch));
        uint32_t lower=locale_lower(ch,true),upper=locale_upper(ch,true);
        int a=ssss_encode_unit(uint16_t(lower),cp),b=ssss_encode_unit(uint16_t(upper),cp);
        wr8(lo+i,a<0?i:a);wr8(up+i,b<0?i:b);
        wr8(mb+28+1+i,(lower!=ch?0x10:upper!=ch?0x20:0));
        wr8(mb+285+i,lower!=ch&&a>=0?a:upper!=ch&&b>=0?b:i);
    }
    extended=previous;
    wr8(dot,'.');wr16(wdot,'.');
    for(unsigned i=0;i<10;++i)wr32(lc+4*i,i==0?dot:empty);
    for(unsigned i=0;i<8;++i)wr8(lc+40+i,127);
    for(unsigned i=0;i<8;++i)wr32(lc+48+4*i,i==0?wdot:wempty);
    ssss_locales.emplace(p,cp);
    return p;
}
static void ssss_create_locale(X86*c){
    uint32_t category=arg(c,0),p=arg(c,1);
    if(category>5||!p){set_errno(c,EINVAL_);set_eax(c,0);return;}
    std::string name=text(p,256);bool cp=false;
    if(!ssss_locale_name(name,cp)){fprintf(stderr,"[crt10-locale] unsupported category=%u name=%s\n",category,name.c_str());set_errno(c,EINVAL_);set_eax(c,0);return;}
    uint32_t loc=ssss_make_locale(c,cp);
    fprintf(stderr,"[crt10-locale] category=%u name=%s codepage=%u result=%08x\n",category,name.c_str(),cp?1252:0,loc);
    set_eax(c,loc);
}
static void ssss_free_locale(X86*c){
    ssss_loc_reset();uint32_t p=arg(c,0);
    if(!p){set_eax(c,0);return;}
    auto it=ssss_locales.find(p);
    if(it==ssss_locales.end())fail("unowned VC10 locale",p);
    ssss_locales.erase(it);heap_free(p);set_eax(c,0);
}
static void ssss_current_locale(X86*c){reset();set_eax(c,ssss_make_locale(c,extended));}
static void ssss_mbstowcs(X86*c){
    reset();uint32_t dst=arg(c,0),src=arg(c,1),cap=arg(c,2);
    const std::string s=text(src);
    uint32_t n=dst?std::min<uint32_t>(cap,s.size()):uint32_t(s.size());
    if(dst){range(dst,2ull*(n+(n<cap)));for(uint32_t i=0;i<n;++i)wr16(dst+2*i,ssss_decode_byte(uint8_t(s[i]),extended));if(n<cap)wr16(dst+2*n,0);}
    set_eax(c,n);
}
static void ssss_wcstombs(X86*c){
    reset();uint32_t dst=arg(c,0),src=arg(c,1),cap=arg(c,2);
    auto s=wtext(src);uint32_t n=0;
    for(auto ch:s){
        if(dst&&n>=cap)break;
        int v=ssss_encode_unit(ch,extended);
        if(v<0){set_errno(c,42);set_eax(c,UINT32_MAX);return;}
        if(dst){range(dst+n,1);wr8(dst+n,v);}++n;
    }
    if(dst&&n<cap){range(dst+n,1);wr8(dst+n,0);}
    set_eax(c,n);
}
template<bool Wide> static std::u16string ssss_path_read(uint32_t p){
    if(!p)return {};
    if(Wide)return wtext(p,32768);
    std::u16string w;for(unsigned char ch:text(p,32768))w.push_back(ch);return w;
}
template<bool Wide> static void ssss_path_write(uint32_t p,const std::u16string&s){
    if(!p)return;
    range(p,uint64_t(s.size()+1)*(Wide?2:1));
    for(size_t i=0;i<s.size();++i){if(Wide)wr16(p+2*i,s[i]);else wr8(p+i,s[i]);}
    if(Wide)wr16(p+2*s.size(),0);else wr8(p+s.size(),0);
}
template<bool Wide> static void ssss_splitpath(X86*c){
    auto s=ssss_path_read<Wide>(arg(c,0));std::u16string drive,dir,file,ext;
    if(s.size()>=2&&s[1]==':'){drive=s.substr(0,2);s.erase(0,2);}
    auto slash=s.find_last_of(u"\\/");if(slash!=s.npos){dir=s.substr(0,slash+1);s.erase(0,slash+1);}
    auto dot=s.find_last_of(u'.');if(dot!=s.npos){ext=s.substr(dot);s.resize(dot);}file=s;
    ssss_path_write<Wide>(arg(c,1),drive);ssss_path_write<Wide>(arg(c,2),dir);
    ssss_path_write<Wide>(arg(c,3),file);ssss_path_write<Wide>(arg(c,4),ext);set_eax(c,0);
}
template<bool Wide> static void ssss_makepath(X86*c){
    auto drive=ssss_path_read<Wide>(arg(c,1)),dir=ssss_path_read<Wide>(arg(c,2)),
      file=ssss_path_read<Wide>(arg(c,3)),ext=ssss_path_read<Wide>(arg(c,4));
    if(!drive.empty()){drive.resize(1);drive+=u":";}
    if(!dir.empty()&&dir.back()!=u'\\'&&dir.back()!=u'/')dir+=u"\\";
    if(!ext.empty()&&ext.front()!=u'.')ext=u"."+ext;
    ssss_path_write<Wide>(arg(c,0),drive+dir+file+ext);set_eax(c,0);
}
static void ssss_wfullpath(X86*c){
    uint32_t dst=arg(c,0),src=arg(c,1),cap=arg(c,2);
    if(!src){set_errno(c,EINVAL_);set_eax(c,0);return;}
    uint32_t a[]={src,0,0,0};
    uint32_t need=win32_call(c,"GetFullPathNameW",a,4);
    if(!need||need>32768){set_errno(c,EINVAL_);set_eax(c,0);return;}
    bool allocated=!dst;
    if(allocated){cap=need;dst=heap_alloc(cap*2,true);}
    if(!dst||cap<need){set_errno(c,dst?ERANGE_:ENOMEM_);set_eax(c,0);return;}
    a[1]=cap;a[2]=dst;
    uint32_t n=win32_call(c,"GetFullPathNameW",a,4);
    if(!n||n>=cap){if(allocated)heap_free(dst);set_errno(c,ERANGE_);set_eax(c,0);return;}
    set_eax(c,dst);
}
static void ssss_ldiv(X86*c){
    int32_t a=int32_t(arg(c,0)),b=int32_t(arg(c,1));
    if(!b||(a==INT32_MIN&&b==-1))fail("invalid ldiv divisor");
    set_eax(c,uint32_t(a/b));c->r[R_EDX]=uint32_t(a%b);
}
