#include "runtime/imports.h"
#include "runtime/guest.h"
#include "wire.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
extern "C" int ssss_import_class(uint32_t);
static thread_local X86* active=nullptr;
static thread_local unsigned trace_imports=0,trace_entries=0;
#ifdef SSSS_STARTUP_SMOKE
static thread_local bool ssss_crt_returned=false;
static bool beyond_crt(){const char*p=std::getenv("SSSS_PROBE_BEYOND_CRT");return p&&strcmp(p,"1")==0;}
#endif
static void pack(Wire&w,const X86&c){
    memcpy(w.r,c.r,sizeof w.r);w.eip=c.eip;w.cf=c.eflags_cf;w.zf=c.eflags_zf;w.sf=c.eflags_sf;
    w.of=c.eflags_of;w.pf=c.eflags_pf;w.af=c.eflags_af;w.fs=c.fs_base;w.top=c.fpu_top;w.sw=c.fpu_sw;
    memcpy(w.st,c.st,sizeof w.st);memcpy(w.xmm,c.xmm,sizeof w.xmm);
}
static void unpack(X86&c,const Wire&w){
    memcpy(c.r,w.r,sizeof w.r);c.eip=w.eip;c.eflags_cf=w.cf;c.eflags_zf=w.zf;c.eflags_sf=w.sf;
    c.eflags_of=w.of;c.eflags_pf=w.pf;c.eflags_af=w.af;c.fs_base=w.fs;c.fpu_top=w.top&7;c.fpu_sw=(uint16_t)w.sw;
    for(unsigned i=0;i<8;i++)if(memcmp(&c.st[i],&w.st[i],8))c.st_exact[i]=0;
    memcpy(c.st,w.st,sizeof w.st);memcpy(c.xmm,w.xmm,sizeof w.xmm);
}
extern "C" void* ssss_guest_ptr(uint32_t a,size_t n){if(!g_mem||a<0x10000u||a>GUEST_SIZE||n>GUEST_SIZE-a){fprintf(stderr,"GUEST_MEMORY_FAULT %08x %zu\n",a,n);abort();}return g_mem+a;}
extern "C" void* ssss_guest_atomic32(uint32_t a){if(a&3u)abort();return ssss_guest_ptr(a,4);}
extern "C" int ssss_host_is_import(uint32_t a){return imports_is_trampoline(a);}
#ifdef SSSS_VC10_SCOPED
extern "C" int ssss_guest_range_valid(uint32_t a,size_t n){
    return g_mem && a>=0x10000u && a<=GUEST_SIZE && n<=GUEST_SIZE-a && gm_valid(a,n);
}
extern "C" int ssss_host_is_vc10_longjmp(uint32_t a){
    const char*n=imports_describe(a);
    return n && (!strcmp(n,"MSVCR100.dll!longjmp") || !strcmp(n,"msvcr100.dll!longjmp"));
}
#endif
static void strict(X86*c,uint32_t a){
    const char*n=imports_describe(a);int kind=ssss_import_class(a);
    if(trace_imports++<4096||kind!=1)fprintf(stderr,"[guest-import] %s addr=%08x eip=%08x esp=%08x ecx=%08x class=%d\n",n?n:"unknown",a,c->eip,c->r[R_ESP],c->r[R_ECX],kind);
    if(kind!=1){
        fprintf(stderr,"IMPORT_NOT_READY %s\n",n?n:"unknown");fflush(stderr);
#ifdef SSSS_STARTUP_SMOKE
        if(beyond_crt()&&ssss_crt_returned&&n){
            fprintf(stderr,"SSSS_POST_CRT_IMPORT_BOUNDARY: %s\n",n);
            fflush(stderr);std::_Exit(42);
        }
#endif
        abort();
    }
    if(!imports_dispatch(c,a)){fprintf(stderr,"IMPORT_DISPATCH_FAILED %s\n",n?n:"unknown");fflush(stderr);abort();}
#ifdef SSSS_STARTUP_SMOKE
    // This is a diagnostic executable only; never compiled into the IPA.
    // Stop after the real top-level CRT initializer table has returned.
    static thread_local bool locale_returned=false,init_e_returned=false;
    if(n&&strstr(n,"!_create_locale")&&c->r[R_EAX])locale_returned=true;
    if(n&&strstr(n,"!_initterm_e")&&c->r[R_EAX]==0)init_e_returned=true;
    if(!ssss_crt_returned&&n&&strstr(n,"!_initterm")&&!strstr(n,"!_initterm_e")&&locale_returned&&init_e_returned){
        ssss_crt_returned=true;
        fprintf(stderr,"SSSS_REAL_STARTUP_COMPLETE: original C and C++ initializer tables returned; gameplay and Steam not tested\n");
        fflush(stdout);fflush(stderr);if(!beyond_crt())std::_Exit(0);
    }
#endif
}
extern "C" void ssss_host_import(Wire*w,uint32_t a){
    X86 c{};if(active)c=*active;else{c.eflags_misc=0x202;c.fpu_cw=0x37f;c.fpu_tag=0xffff;}
    unpack(c,*w);X86*prev=active;active=&c;strict(&c,a);active=prev;pack(*w,c);
}
extern "C" void ssss_bridge_enter(X86*c,uint32_t a){
    if(trace_entries++<512)fprintf(stderr,"[guest-entry] target=%08x eip=%08x esp=%08x\n",a,c->eip,c->r[R_ESP]);
    if(imports_is_trampoline(a)){strict(c,a);return;}
    if(!ssss_aot_has(a)){fprintf(stderr,"UNRESOLVED_ENTRY %08x\n",a);abort();}
    uint32_t sp=c->r[R_ESP];if(sp<0x10000||!gm_valid(sp,4)){fprintf(stderr,"INVALID_GUEST_STACK target=%08x esp=%08x\n",a,sp);fflush(stderr);abort();}
    uint32_t ret=rd32(sp);Wire w{};pack(w,*c);X86*prev=active;active=c;
    ssss_aot_enter(&w,a);active=prev;unpack(*c,w);
    if(c->r[R_ESP]<sp+4u){fputs("RETURN_ABI_NOT_READY\n",stderr);abort();}c->eip=ret;
}
