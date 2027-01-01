#include <strings.h>
// Maps a trampoline to a hot leaf once, after the ordinary path has served it
// SSSS_HOT_WARMUP times, and only when the strict classifier accepts it.
extern "C" int ssss_hot_import(unsigned kind,uint32_t sp,uint32_t*eax);
enum { SSSS_HOT_WARMUP=64,SSSS_HOT_READY=128 };
static uint8_t ssss_hot_state[TRAMP_MAX];
static uint8_t ssss_hot_resolve(uint32_t a){
    static const struct {const char*name;uint8_t argc,kind;} leaves[]={
        {"KERNEL32.dll!EnterCriticalSection",1,1},{"KERNEL32.dll!LeaveCriticalSection",1,2},
        {"KERNEL32.dll!GetCurrentThreadId",0,3},{"KERNEL32.dll!TlsGetValue",1,4},
        {"KERNEL32.dll!TlsSetValue",2,5},{"KERNEL32.dll!InterlockedIncrement",1,6},
        {"KERNEL32.dll!InterlockedDecrement",1,7},{"MSVCR100.dll!memcpy",ARGC_CDECL,8},
        {"MSVCR100.dll!memmove",ARGC_CDECL,8},{"MSVCR100.dll!memset",ARGC_CDECL,9}};
    const char*n=imports_describe(a);
    if(n&&ssss_import_class(a)==1)for(const auto&l:leaves)
        if(!strcasecmp(n,l.name)&&imports_argc(a)==l.argc)return l.kind;
    return 0;
}
static int ssss_hot_off(){static const bool off=recomp_env("SSSS_NO_HOT_IMPORTS")!=nullptr;return off;}
// Returns the bytes to pop, or 0 for the ordinary path.
extern "C" uint32_t ssss_hot_call(uint32_t a,uint32_t sp,uint32_t*eax){
    if(a<TRAMP_BASE||a>=TRAMP_BASE+TRAMP_MAX*TRAMP_STRIDE||(a-TRAMP_BASE)%TRAMP_STRIDE)return 0;
    uint8_t*slot=&ssss_hot_state[(a-TRAMP_BASE)/TRAMP_STRIDE];
    uint8_t s=__atomic_load_n(slot,__ATOMIC_RELAXED);
    if(s<SSSS_HOT_WARMUP){__atomic_store_n(slot,uint8_t(s+1),__ATOMIC_RELAXED);return 0;}
    if(s==SSSS_HOT_WARMUP){
        s=uint8_t(SSSS_HOT_READY+(ssss_hot_off()?0:ssss_hot_resolve(a)));
        __atomic_store_n(slot,s,__ATOMIC_RELAXED);
    }
    const unsigned kind=s-SSSS_HOT_READY;
    if(!kind||!ssss_hot_import(kind,sp,eax))return 0;
    static const uint8_t pop[]={0,8,8,4,8,12,8,8,4,4};
    return pop[kind];
}
