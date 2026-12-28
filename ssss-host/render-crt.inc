
// Secure scanner: string-like conversions consume an additional unsigned
// buffer capacity on the x86 vararg stack. Numeric conversions do not.
static void ssss_sscanf_s(X86*c){
    if(!arg(c,0)||!arg(c,1)){set_errno(c,EINVAL_);set_eax(c,UINT32_MAX);return;}
    Input in;in.address=arg(c,0);
    set_eax(c,scan(in,arg(c,1),Args{c->r[R_ESP]+12},false,true));
}
static void ssss_wsprintf_w(X86*c){
    const uint32_t dest=arg(c,0),fmt=arg(c,1);
    if(!dest||!fmt){set_eax(c,UINT32_MAX);return;}
    // wsprintf supports the old integer/text formats, not floating point or
    // %n. Enforce the documented 1024-character output limit.
    const auto f=read_units(fmt,true);
    for(size_t i=0;i<f.size();++i)if(f[i]=='%'){
        if(++i>=f.size()){set_eax(c,UINT32_MAX);return;}
        if(f[i]=='%')continue;
        while(i<f.size()&&(f[i]=='-'||f[i]=='#'||f[i]=='0'||f[i]=='.'||(f[i]>='1'&&f[i]<='9')||f[i]=='h'||f[i]=='l'||f[i]=='w'))++i;
        if(i>=f.size()||!std::strchr("cCsSdiuxXp",char(f[i]))){set_eax(c,UINT32_MAX);return;}
    }
    const auto out=format(fmt,Args{c->r[R_ESP]+12},true);
    if(out.size()>=1024||!gm_valid(dest,(out.size()+1)*2)){set_eax(c,UINT32_MAX);return;}
    for(unsigned i=0;i<out.size();++i)store(dest,i,out[i],true);
    store(dest,uint32_t(out.size()),0,true);set_eax(c,uint32_t(out.size()));
}
