
// Local, user-independent compatibility utilities only.
// The adapter has no Steam client or ownership/account/session state.
// Historical ISteamUtils007 ABI, x86 thiscall (ECX holds this).
#include <mutex>
#include "memory.h"
static std::mutex ssss_utils_mutex;
static uint64_t ssss_utils_generation=~uint64_t(0);
static uint32_t ssss_utils_object=0,ssss_utils_country=0,ssss_utils_language=0;
static uint32_t ssss_utils_overlay_position=0;
static constexpr const char* ssss_utils_dll="ssss.localutils";
static constexpr unsigned ssss_utils_slots=26;
static const char*const ssss_utils_names[ssss_utils_slots]={
    "GetSecondsSinceAppActive","GetSecondsSinceComputerActive","GetConnectedUniverse",
    "GetServerRealTime","GetIPCountry","GetImageSize","GetImageRGBA","GetCSERIPPort",
    "GetCurrentBatteryPower","GetAppID","SetOverlayNotificationPosition",
    "IsAPICallCompleted","GetAPICallFailureReason","GetAPICallResult","RunFrame",
    "GetIPCCallCount","SetWarningMessageHook","IsOverlayEnabled","BOverlayNeedsPresent",
    "CheckFileSignature","ShowGamepadTextInput","GetEnteredGamepadTextLength",
    "GetEnteredGamepadTextInput","GetSteamUILanguage","IsSteamRunningInVR",
    "SetOverlayNotificationInset"
};
static void ssss_utils_check(X86*c){
    if(ssss_utils_generation!=mem_generation()||!ssss_utils_object||
       c->r[R_ECX]!=ssss_utils_object||!gm_valid(ssss_utils_object,4)){
        fprintf(stderr,"SSSS_LOCAL_UTILS_INVALID_THIS\n");fflush(stderr);abort();
    }
}
static void ssss_utils_get_country(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);ssss_utils_check(c);
    // No IP geolocation provider; return a stable empty string, not a guessed country.
    set_eax(c,ssss_utils_country);
}
static void ssss_utils_app_id(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);ssss_utils_check(c);
    // Static product identifier of this executable; not a license/ownership assertion.
    set_eax(c,348710u);
}
static void ssss_utils_set_position(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);ssss_utils_check(c);
    const uint32_t p=arg(c,0);
    if(p<=3)ssss_utils_overlay_position=p;
    // Store a local preference only. There is no Steam overlay to position.
    set_eax(c,0);
}
static void ssss_utils_get_language(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);ssss_utils_check(c);
    // Explicit local PT-BR preference, not a Steam client's language.
    set_eax(c,ssss_utils_language);
}
static void ssss_utils_overlay_disabled(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);ssss_utils_check(c);
    set_eax(c,0);
}
static void ssss_utils_accessor(X86*c){
    std::lock_guard<std::mutex> lock(ssss_utils_mutex);
    const uint64_t g=mem_generation();
    if(g!=ssss_utils_generation){
        ssss_utils_generation=g;ssss_utils_object=ssss_utils_country=ssss_utils_language=0;
        ssss_utils_overlay_position=0;
    }
    if(!ssss_utils_object){
        // 4 byte object, 26 DWORD vtable entries, NUL country, local language.
        const uint32_t p=heap_alloc(4+ssss_utils_slots*4+32,true);
        if(!p){set_eax(c,0);return;}
        const uint32_t vt=p+4,country=vt+ssss_utils_slots*4,language=country+4;
        for(unsigned i=0;i<ssss_utils_slots;++i){
            uint32_t t=imports_resolve(ssss_utils_dll,ssss_utils_names[i]);
            if(!t)t=imports_alloc_trampoline(ssss_utils_dll,ssss_utils_names[i],nullptr,ARGC_UNKNOWN);
            if(!t){heap_free(p);set_eax(c,0);return;}
            wr32(vt+4*i,t);
        }
        wr32(p,vt);wr8(country,0);
        const char lang[]="brazilian";
        memcpy(gm_ptr(language),lang,sizeof lang);
        ssss_utils_country=country;ssss_utils_language=language;ssss_utils_object=p;
        fprintf(stderr,"SSSS_LOCAL_UTILS_READY: SteamUtils007 local-only, provider unavailable, authorization unchanged\n");
        fflush(stderr);
    }
    set_eax(c,ssss_utils_object);
}
void ssss_local_utils_init(){
    static const ImportShim table[]={
        {"steam_api.dll","SteamUtils",ARGC_CDECL,ssss_utils_accessor},
        {ssss_utils_dll,"GetIPCountry",0,ssss_utils_get_country},
        {ssss_utils_dll,"GetAppID",0,ssss_utils_app_id},
        {ssss_utils_dll,"SetOverlayNotificationPosition",1,ssss_utils_set_position},
        {ssss_utils_dll,"GetSteamUILanguage",0,ssss_utils_get_language},
        {ssss_utils_dll,"IsOverlayEnabled",0,ssss_utils_overlay_disabled},
        {ssss_utils_dll,"BOverlayNeedsPresent",0,ssss_utils_overlay_disabled}
    };
    imports_register(table,sizeof table/sizeof table[0]);
}
