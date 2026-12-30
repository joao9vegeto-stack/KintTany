// Only expose the original optional-content query as unavailable without a provider.
// No ownership, license, activation, install or download result is supplied.
namespace {
std::mutex ssss_apps_mutex;
uint64_t ssss_apps_gen=~uint64_t(0);
uint32_t ssss_apps_object=0;
constexpr const char* ssss_apps_dll="ssss.localapps";
void ssss_apps_reset(){
    std::lock_guard<std::mutex> l(ssss_apps_mutex);
    if(ssss_apps_gen==mem_generation()&&ssss_apps_object&&heap_owns(ssss_apps_object))heap_free(ssss_apps_object);
    ssss_apps_object=0;
}
const char* ssss_apps_slot(unsigned i){return i==7?"BIsDlcInstalled":nullptr;}
void ssss_apps_dlc_unavailable(X86*c){
    std::lock_guard<std::mutex> l(ssss_apps_mutex);
    set_eax(c,0); // No authorized DLC provider is present; never grant content.
}
void ssss_apps_accessor(X86*c){
    std::lock_guard<std::mutex> l(ssss_apps_mutex);
    uint64_t gen=mem_generation();
    if(ssss_apps_gen!=gen){ssss_apps_gen=gen;ssss_apps_object=0;}
    if(!ssss_apps_object){
        ssss_apps_object=ssss_up_alloc(ssss_apps_dll,ssss_apps_slot);
        if(ssss_apps_object){fprintf(stderr,"SSSS_LOCAL_APPS_READY: optional content unavailable; ownership unverified\n");fflush(stderr);}
    }
    set_eax(c,ssss_apps_object);
}
}
void ssss_local_apps_init(){
    static const ImportShim shims[]={
        {"steam_api.dll","SteamApps",ARGC_CDECL,ssss_apps_accessor},
        {ssss_apps_dll,"BIsDlcInstalled",1,ssss_apps_dlc_unavailable}
    };
    imports_register(shims,sizeof shims/sizeof shims[0]);
}
