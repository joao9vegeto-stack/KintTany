
// Local callback registration bookkeeping only. Historical Steamworks SDK
// CCallbackBase x86: vptr @0, flags @4, callback id @8. No event provider is
// installed here. Never generate authentication, ownership, or call results.
#include <map>
#include <mutex>
#include "memory.h"
static std::mutex ssss_callback_mutex;
static uint64_t ssss_callback_gen=~uint64_t(0);
static std::map<uint32_t,uint32_t> ssss_callbacks;
static std::map<std::pair<uint32_t,uint64_t>,bool> ssss_results;
static void ssss_callback_reset(){
    const uint64_t g=mem_generation();
    if(g!=ssss_callback_gen){ssss_callbacks.clear();ssss_results.clear();ssss_callback_gen=g;}
}
static bool ssss_callback_valid(uint32_t p){
    if(p<0x10000u||!gm_valid(p,12))return false;
    uint32_t vt=rd32(p);
    return vt>=0x10000u&&gm_valid(vt,12)&&rd32(vt)&&rd32(vt+4)&&rd32(vt+8);
}
static void ssss_callback_error(const char*n,uint32_t p){
    fprintf(stderr,"[platform-callback] invalid object %s %08x\n",n,p);
    fflush(stderr);abort();
}
static void ssss_register_callback(X86*c){
    std::lock_guard<std::mutex> guard(ssss_callback_mutex);ssss_callback_reset();
    uint32_t p=arg(c,0),id=arg(c,1);
    if(!ssss_callback_valid(p)||!id||id>INT32_MAX||
       (ssss_callbacks.size()>=4096&&!ssss_callbacks.count(p)))ssss_callback_error("register",p);
    ssss_callbacks[p]=id;wr32(p+8,id);wr8(p+4,rd8(p+4)|1u);
}
static void ssss_unregister_callback(X86*c){
    std::lock_guard<std::mutex> guard(ssss_callback_mutex);ssss_callback_reset();
    uint32_t p=arg(c,0);
    if(!ssss_callback_valid(p))ssss_callback_error("unregister",p);
    ssss_callbacks.erase(p);wr8(p+4,rd8(p+4)&~1u);
}
static void ssss_register_result(X86*c){
    std::lock_guard<std::mutex> guard(ssss_callback_mutex);ssss_callback_reset();
    uint32_t p=arg(c,0);uint64_t h=uint64_t(arg(c,1))|(uint64_t(arg(c,2))<<32);
    auto key=std::make_pair(p,h);
    if(!ssss_callback_valid(p)||!h||(ssss_results.size()>=4096&&!ssss_results.count(key)))ssss_callback_error("register-result",p);
    ssss_results[key]=true;
    // No completed result exists. No event will be delivered or fabricated.
}
static void ssss_unregister_result(X86*c){
    std::lock_guard<std::mutex> guard(ssss_callback_mutex);ssss_callback_reset();
    uint32_t p=arg(c,0);uint64_t h=uint64_t(arg(c,1))|(uint64_t(arg(c,2))<<32);
    if(!ssss_callback_valid(p))ssss_callback_error("unregister-result",p);
    ssss_results.erase(std::make_pair(p,h));
}
static void ssss_pump_callbacks(X86*c){
    (void)c;
    std::lock_guard<std::mutex> guard(ssss_callback_mutex);ssss_callback_reset();
    static uint64_t logged=~uint64_t(0);
    if(logged!=ssss_callback_gen){
        logged=ssss_callback_gen;
        fprintf(stderr,"[platform-callback] no authorized event provider; no callbacks dispatched\n");
    }
}
static void ssss_register_callback_abi(){
    const ImportShim table[]={
        {"steam_api.dll","SteamAPI_RegisterCallback",ARGC_CDECL,ssss_register_callback},
        {"steam_api.dll","SteamAPI_UnregisterCallback",ARGC_CDECL,ssss_unregister_callback},
        {"steam_api.dll","SteamAPI_RegisterCallResult",ARGC_CDECL,ssss_register_result},
        {"steam_api.dll","SteamAPI_UnregisterCallResult",ARGC_CDECL,ssss_unregister_result},
        {"steam_api.dll","SteamAPI_RunCallbacks",ARGC_CDECL,ssss_pump_callbacks}
    };
    imports_register(table,sizeof table/sizeof table[0]);
}
void ssss_callback_abi_init(){ssss_register_callback_abi();}
