// Local-only disconnected account state and explicit app-owned progression.
// No successful Steam initialization, valid account ID, license, session,
// ticket, cloud result, entitlement, or synthetic callback is created.
#include "ssss-platform/local-progress.hpp"
namespace {
namespace sprogress=ssss::progress;
std::mutex ssss_up_mutex;
uint64_t ssss_up_gen=~uint64_t(0);
uint32_t ssss_up_user=0,ssss_up_stats=0,ssss_up_empty=0;
std::unique_ptr<sprogress::Progress> ssss_up_progress;
constexpr const char* ssss_user_dll="ssss.localuser";
constexpr const char* ssss_stats_dll="ssss.localstats";
constexpr unsigned ssss_up_slots=64;
void ssss_up_reset_locked(){
    if(ssss_up_progress){try{auto s=ssss_up_progress->flush();if(s!=sprogress::Status::ok&&s!=sprogress::Status::not_loaded)fprintf(stderr,"SSSS_LOCAL_PROGRESS_FLUSH_FAILED\n");}catch(...){fprintf(stderr,"SSSS_LOCAL_PROGRESS_FLUSH_FAILED\n");}}
    if(ssss_up_gen==mem_generation()){
        if(ssss_up_user&&heap_owns(ssss_up_user))heap_free(ssss_up_user);
        if(ssss_up_stats&&heap_owns(ssss_up_stats))heap_free(ssss_up_stats);
    }
    ssss_up_user=ssss_up_stats=ssss_up_empty=0;ssss_up_progress.reset();
}
void ssss_up_reset(){std::lock_guard<std::mutex> l(ssss_up_mutex);ssss_up_reset_locked();}
void ssss_up_sync(){auto g=mem_generation();if(g!=ssss_up_gen){ssss_up_reset_locked();ssss_up_gen=g;}}
bool ssss_up_this(X86*c,uint32_t obj){return obj&&ssss_up_gen==mem_generation()&&c->r[R_ECX]==obj&&gm_valid(obj,4);}
void ssss_user_offline(X86*c){std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);}
void ssss_user_invalid_id(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);
    // MSVC x86 CSteamID by-value return: hidden guest destination, returned in EAX.
    uint32_t out=arg(c,0);if(!ssss_up_this(c,ssss_up_user)||!ssss_save_span(out,8))return;
    wr32(out,0);wr32(out+4,0);set_eax(c,out);
}
void ssss_user_no_folder(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);
    uint32_t out=arg(c,0),n=arg(c,1);if(ssss_up_this(c,ssss_up_user)&&n&&n<=INT32_MAX&&ssss_save_span(out,n))wr8(out,0);
}
const char* ssss_user_slot(unsigned i){switch(i){case 0:return "GetHSteamUser";case 1:return "BLoggedOn";case 2:return "GetSteamID";case 6:return "GetUserDataFolder";default:return nullptr;}}
const char* ssss_stats_slot(unsigned i){switch(i){case 0:return "RequestCurrentStats";case 1:return "GetStatFloat";case 2:return "GetStatInt";case 3:return "SetStatFloat";case 4:return "SetStatInt";case 6:return "GetAchievement";case 7:return "SetAchievement";case 8:return "ClearAchievement";case 10:return "StoreStats";case 12:return "GetAchievementDisplayAttribute";default:return nullptr;}}
uint32_t ssss_up_alloc(const char* dll,const char*(*slot)(unsigned)){
    uint32_t obj=heap_alloc(4+ssss_up_slots*4+4,true);if(!obj)return 0;
    uint32_t vt=obj+4;
    for(unsigned i=0;i<ssss_up_slots;++i){const char* n=slot(i);char unknown[40];if(!n){snprintf(unknown,sizeof unknown,"UnavailableSlot%u",i);n=unknown;}
        uint32_t t=imports_resolve(dll,n);if(!t)t=imports_alloc_trampoline(dll,n,nullptr,ARGC_UNKNOWN);
        if(!t){heap_free(obj);return 0;}wr32(vt+4*i,t);}
    wr32(obj,vt);return obj;
}
void ssss_user_accessor(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);ssss_up_sync();
    if(!ssss_up_user){ssss_up_user=ssss_up_alloc(ssss_user_dll,ssss_user_slot);if(ssss_up_user){fprintf(stderr,"SSSS_LOCAL_USER_READY: disconnected, invalid identity, no account or license\n");fflush(stderr);}}
    set_eax(c,ssss_up_user);
}
void ssss_stats_accessor(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);ssss_up_sync();
    try{
        if(!ssss_up_stats){
            char user[4096]={};const char* test=std::getenv("SSSS_LOCAL_PROGRESS_TEST_ROOT");std::string root;
            if(test&&*test)root=test;else if(os_user_data_dir("SSSS2iOS",user,sizeof user)==0&&*user)root=std::string(user)+"/local-progress";
            if(!root.empty()&&std::filesystem::path(root).is_absolute()){
                std::error_code ec;std::filesystem::create_directories(root,ec);
                if(!ec){auto store=std::make_unique<sprogress::Progress>(root);auto status=store->load();
                    if(status==sprogress::Status::ok||status==sprogress::Status::missing)ssss_up_progress=std::move(store);}
            }
            ssss_up_stats=ssss_up_alloc(ssss_stats_dll,ssss_stats_slot);
            if(ssss_up_stats){ssss_up_empty=ssss_up_stats+4+ssss_up_slots*4;wr8(ssss_up_empty,0);fprintf(stderr,"SSSS_LOCAL_STATS_READY: local=%d no remote provider\n",int(bool(ssss_up_progress)));fflush(stderr);}
        }
        set_eax(c,ssss_up_stats);
    }catch(...){set_eax(c,0);}
}
bool ssss_stats_ready(X86*c){return ssss_up_this(c,ssss_up_stats)&&bool(ssss_up_progress);}
void ssss_stats_request(X86*c){std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);/* no remote request or fabricated completion */}
template<sprogress::Type T> void ssss_stats_get(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);try{
        std::string key;uint32_t out=arg(c,1);constexpr unsigned width=T==sprogress::Type::achievement?1:4;
        if(!ssss_stats_ready(c)||!ssss_save_name(arg(c,0),key)||!ssss_save_span(out,width))return;
        sprogress::Value v{};if(ssss_up_progress->get(key,T,v)!=sprogress::Status::ok)return;
        if constexpr(T==sprogress::Type::achievement)wr8(out,uint8_t(v.bits));else wr32(out,v.bits);set_eax(c,1);
    }catch(...){}
}
template<sprogress::Type T> void ssss_stats_set(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);try{std::string key;
        if(ssss_stats_ready(c)&&ssss_save_name(arg(c,0),key)&&ssss_up_progress->set(key,{T,arg(c,1)})==sprogress::Status::ok)set_eax(c,1);
    }catch(...){}
}
template<bool V> void ssss_stats_achievement(X86*c){
    std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);try{std::string key;
        if(ssss_stats_ready(c)&&ssss_save_name(arg(c,0),key)&&ssss_up_progress->set(key,sprogress::achievement(V))==sprogress::Status::ok)set_eax(c,1);
    }catch(...){}
}
void ssss_stats_store(X86*c){std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,0);try{if(ssss_stats_ready(c)&&ssss_up_progress->flush()==sprogress::Status::ok)set_eax(c,1);}catch(...){}}
void ssss_stats_attribute(X86*c){std::lock_guard<std::mutex> l(ssss_up_mutex);set_eax(c,ssss_up_this(c,ssss_up_stats)?ssss_up_empty:0);}
}
void ssss_local_user_progress_init(){
    using T=sprogress::Type;
    static const ImportShim shims[]={
        {"steam_api.dll","SteamUser",ARGC_CDECL,ssss_user_accessor},
        {ssss_user_dll,"GetHSteamUser",0,ssss_user_offline},{ssss_user_dll,"BLoggedOn",0,ssss_user_offline},
        {ssss_user_dll,"GetSteamID",1,ssss_user_invalid_id},{ssss_user_dll,"GetUserDataFolder",2,ssss_user_no_folder},
        {"steam_api.dll","SteamUserStats",ARGC_CDECL,ssss_stats_accessor},
        {ssss_stats_dll,"RequestCurrentStats",0,ssss_stats_request},
        {ssss_stats_dll,"GetStatFloat",2,ssss_stats_get<T::real>},{ssss_stats_dll,"GetStatInt",2,ssss_stats_get<T::integer>},
        {ssss_stats_dll,"SetStatFloat",2,ssss_stats_set<T::real>},{ssss_stats_dll,"SetStatInt",2,ssss_stats_set<T::integer>},
        {ssss_stats_dll,"GetAchievement",2,ssss_stats_get<T::achievement>},{ssss_stats_dll,"SetAchievement",1,ssss_stats_achievement<true>},
        {ssss_stats_dll,"ClearAchievement",1,ssss_stats_achievement<false>},{ssss_stats_dll,"StoreStats",0,ssss_stats_store},
        {ssss_stats_dll,"GetAchievementDisplayAttribute",2,ssss_stats_attribute}
    };imports_register(shims,sizeof shims/sizeof shims[0]);
}
