// Second-stage SSSS2iOS compatibility. Exact imports from run 52329700997.
// No Steam substitutions, no unverified MSVC C++ object/vtable layouts.
#include "crt_internal.h"
#include <cstring>
static bool ssss_range(uint32_t p,uint32_t n){return p&&gm_valid(p,n);}
static void ssss_atomic_add(X86*c){
    auto p=arg(c,0);
    if(!ssss_range(p,4)||(p&3)){set_last_error(87);set_eax(c,0);return;}
    set_eax(c,recomp_lock_xadd32(p,arg(c,1)));
}
static void ssss_atomic_cmp(X86*c){
    auto p=arg(c,0);
    if(!ssss_range(p,4)||(p&3)){set_last_error(87);set_eax(c,0);return;}
    set_eax(c,recomp_lock_cmpxchg32(p,arg(c,2),arg(c,1)));
}
static void ssss_equal_rect(X86*c){
    auto a=arg(c,0),b=arg(c,1);
    set_eax(c,ssss_range(a,16)&&ssss_range(b,16)&&!std::memcmp(gm_ptr(a),gm_ptr(b),16));
}
static void ssss_offset_rect(X86*c){
    auto a=arg(c,0);
    if(!ssss_range(a,16)){set_eax(c,0);return;}
    auto dx=arg(c,1),dy=arg(c,2);
    for(unsigned i=0;i<4;++i)wr32(a+4*i,rd32(a+4*i)+(i%2?dy:dx));
    set_eax(c,1);
}
static void ssss_net16(X86*c){
    uint32_t n=arg(c,0)&0xffff;set_eax(c,((n&0xff)<<8)|(n>>8));
}
static void ssss_net32(X86*c){
    uint32_t n=arg(c,0);set_eax(c,((n&0xff)<<24)|((n&0xff00)<<8)|((n>>8)&0xff00)|(n>>24));
}
template<bool move> static void ssss_secure_copy(X86*c){
    uint32_t dst=arg(c,0),cap=arg(c,1),src=arg(c,2),n=arg(c,3);
    if(!n){set_eax(c,0);return;}
    uint32_t e=0;
    if(!ssss_range(dst,cap)||!ssss_range(src,n))e=22;
    else if(n>cap)e=34;
    else if(!move&&uint64_t(dst)<uint64_t(src)+n&&uint64_t(src)<uint64_t(dst)+n)e=22;
    if(e){if(ssss_range(dst,cap))std::memset(gm_ptr(dst),0,cap);crt::set_errno(c,e);set_eax(c,e);return;}
    std::memmove(gm_ptr(dst),gm_ptr(src),n);set_eax(c,0);
}
static void ssss_bstr_alloc(X86*c){
    uint32_t src=arg(c,0);if(!src){set_eax(c,0);return;}
    uint32_t n=0;bool terminated=false;
    while(n<0x800000u&&uint64_t(src)+2ull*n+2<=GUEST_SIZE){
        if(!rd16(src+2*n)){terminated=true;break;}++n;
    }
    if(!terminated){set_eax(c,0);return;}
    uint32_t raw=heap_alloc(n*2+6,true);
    if(!raw){set_eax(c,0);return;}
    wr32(raw,n*2);if(n)std::memcpy(gm_ptr(raw+4),gm_ptr(src),n*2);
    set_eax(c,raw+4);
}
static void ssss_bstr_free(X86*c){
    uint32_t p=arg(c,0);
    if(p>=4&&heap_owns(p-4)&&heap_size(p-4)>=6&&rd32(p-4)<=heap_size(p-4)-6&&!(rd32(p-4)&1))heap_free(p-4);
    set_eax(c,0);
}
static void ssss_shader_version(X86*c){
    auto p=arg(c,0);set_eax(c,ssss_range(p,4)?rd32(p):0);
}
static void ssss_register_next(){
    // VC8/VC10 share these documented x86 cdecl interfaces. Internal FILE
    // layout, x87 and callback behavior still require end-to-end AOT testing.
    static const char*const names[]={
        "fopen","_wfopen","fclose","fputs","fgets","fread","fseek","ftell","sscanf","swscanf","printf",
        "qsort","_endthreadex","_beginthreadex","_localtime64","clock","_time64","getenv",
        "_onexit","_cexit","_exit","exit","_initterm","_initterm_e","_amsg_exit","__getmainargs",
        "_lock","_unlock","setlocale","___mb_cur_max_func","_controlfp_s","_controlfp",
        "_CIlog10","_CIpow","_CIacos","_CIasin","_CIatan","_CIlog","_CItan","_CIcos","_CIsin","_CIsqrt","_CIatan2","_CIexp"
    };
    for(const char*n:names)ssss_alias("msvcr100.dll",n,"msvcr80.dll",n);
    const ImportShim shims[]={
        {"kernel32.dll","InterlockedExchangeAdd",2,ssss_atomic_add},
        {"kernel32.dll","InterlockedCompareExchange",3,ssss_atomic_cmp},
        {"user32.dll","EqualRect",2,ssss_equal_rect},
        {"user32.dll","OffsetRect",3,ssss_offset_rect},
        {"ws2_32.dll","ntohs",1,ssss_net16},{"ws2_32.dll","htons",1,ssss_net16},
        {"ws2_32.dll","ntohl",1,ssss_net32},{"ws2_32.dll","htonl",1,ssss_net32},
        {"msvcr100.dll","memcpy_s",ARGC_CDECL,ssss_secure_copy<false>},
        {"msvcr100.dll","memmove_s",ARGC_CDECL,ssss_secure_copy<true>},
        {"oleaut32.dll","SysAllocString",1,ssss_bstr_alloc},
        {"oleaut32.dll","SysFreeString",1,ssss_bstr_free},
        {"d3dx9_43.dll","D3DXGetShaderVersion",1,ssss_shader_version}
    };
    imports_register(shims,sizeof shims/sizeof shims[0]);
}
