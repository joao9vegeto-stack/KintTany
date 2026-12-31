// Local save compatibility, historical RemoteStorage012 slots observed in SSSS.
// No cloud, network, account, entitlement, or successful Steam initialization.
#include "ssss-platform/local.hpp"
#include <filesystem>
#include <memory>
#include <cstdlib>
#include <climits>
namespace {
namespace sf=std::filesystem;
using SsssSaveStore=ssss::local::Store;
using SsssSaveBytes=ssss::local::Bytes;
using SsssSaveResult=ssss::local::Result;
std::mutex ssss_save_mutex;
uint64_t ssss_save_generation=~uint64_t(0);
uint32_t ssss_save_object=0;
std::unique_ptr<SsssSaveStore> ssss_save_store;
std::string ssss_save_root;
constexpr const char* ssss_save_dll="ssss.localstorage";
constexpr unsigned ssss_save_slots=64;
constexpr uint32_t ssss_save_limit=64u*1024u*1024u;
// Migrate only real existing files. Keep the old directory intact; never
// replace a newer file in Documents or follow a symlink out of either root.
bool ssss_save_migrate(const std::string& previous,const std::string& current){
    if(previous==current||previous.empty())return true;
    std::error_code ec;
    auto st=sf::symlink_status(previous,ec);
    if(ec==std::errc::no_such_file_or_directory||(!ec&&!sf::exists(st)))return true;
    if(ec||!sf::is_directory(st))return false;
    SsssSaveStore from(previous),to(current);
    sf::directory_iterator it(previous,ec),end;
    for(;!ec&&it!=end;it.increment(ec)){
        const std::string name=it->path().filename().string();
        if(!ssss::local::name_ok(name))continue;
        auto status=it->symlink_status(ec);if(ec)return false;
        if(!sf::is_regular_file(status))continue;
        SsssSaveBytes old,existing;
        auto present=to.read(name,existing);
        if(present==SsssSaveResult::ok)continue;
        if(present!=SsssSaveResult::missing||from.read(name,old)!=SsssSaveResult::ok||
           to.write(name,old)!=SsssSaveResult::ok||to.read(name,existing)!=SsssSaveResult::ok||old!=existing)return false;
        fprintf(stderr,"SSSS_SAVE_MIGRATED name=%s bytes=%zu\n",name.c_str(),old.size());
    }
    return !ec;
}
void ssss_save_reset_locked(){
    if(ssss_save_generation==mem_generation()&&ssss_save_object&&heap_owns(ssss_save_object))
        heap_free(ssss_save_object);
    ssss_save_object=0;ssss_save_store.reset();ssss_save_root.clear();
}
void ssss_save_reset(){std::lock_guard<std::mutex> l(ssss_save_mutex);ssss_save_reset_locked();}
bool ssss_save_ready(X86*c){
    return ssss_save_generation==mem_generation()&&ssss_save_object&&ssss_save_store&&
        c->r[R_ECX]==ssss_save_object&&gm_valid(ssss_save_object,4);
}
bool ssss_save_span(uint32_t p,uint32_t n){return p>=0x10000u&&gm_valid(p,n);}
bool ssss_save_name(uint32_t p,std::string& name){
    name.clear();
    for(unsigned i=0;i<=120;++i){
        if(p>UINT32_MAX-i||!ssss_save_span(p+i,1))return false;
        char ch=char(rd8(p+i));if(!ch)return ssss::local::name_ok(name);
        name.push_back(ch);
    }
    return false;
}
bool ssss_save_stats(uint64_t& total,uint32_t& count){
    total=0;count=0;std::error_code e;
    sf::directory_iterator it(ssss_save_root,e),end;
    for(;!e&&it!=end;it.increment(e)){
        auto name=it->path().filename().string();
        if(!ssss::local::name_ok(name))continue;
        auto st=it->symlink_status(e);if(e)return false;
        if(!sf::is_regular_file(st))continue;
        auto n=it->file_size(e);if(e||n>UINT64_MAX-total||count==UINT32_MAX)return false;
        total+=n;++count;
    }
    return !e;
}
void ssss_save_write(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{
        std::string name;uint32_t data=arg(c,1),n=arg(c,2);
        if(!ssss_save_ready(c)||!ssss_save_name(arg(c,0),name)||n>ssss_save_limit||(n&&!ssss_save_span(data,n))){
            fprintf(stderr,"SSSS_SAVE_WRITE_REJECTED invalid ABI or name bytes=%u\n",n);return;
        }
        fprintf(stderr,"SSSS_SAVE_WRITE_REQUEST name=%s bytes=%u\n",name.c_str(),n);
        SsssSaveBytes old;auto status=ssss_save_store->read(name,old);
        if(status!=SsssSaveResult::ok&&status!=SsssSaveResult::missing){
            fprintf(stderr,"SSSS_SAVE_WRITE_FAILED old file status=%d\n",int(status));return;
        }
        uint64_t used=0;uint32_t count=0;
        if(!ssss_save_stats(used,count)||used<old.size()||used-old.size()+n>ssss_save_limit){
            fprintf(stderr,"SSSS_SAVE_WRITE_FAILED quota or directory status\n");return;
        }
        SsssSaveBytes b(n);if(n)memcpy(b.data(),gm_ptr(data),n);
        auto result=ssss_save_store->write(name,b);
        SsssSaveBytes verify;
        if(result==SsssSaveResult::ok&&ssss_save_store->read(name,verify)==SsssSaveResult::ok&&verify==b){
            set_eax(c,1);
            fprintf(stderr,"SSSS_SAVE_WRITE_VERIFIED name=%s bytes=%u\n",name.c_str(),n);
        }else fprintf(stderr,"SSSS_SAVE_WRITE_FAILED name=%s status=%d\n",name.c_str(),int(result));
    }catch(...){fprintf(stderr,"SSSS_SAVE_WRITE_EXCEPTION\n");set_eax(c,0);}
}
void ssss_save_read(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{
        std::string name;uint32_t data=arg(c,1),n=arg(c,2);
        if(!ssss_save_ready(c)||!ssss_save_name(arg(c,0),name)||n>ssss_save_limit||(n&&!ssss_save_span(data,n))){
            fprintf(stderr,"SSSS_SAVE_READ_REJECTED invalid ABI or name bytes=%u\n",n);return;
        }
        SsssSaveBytes b;auto result=ssss_save_store->read(name,b);
        if(result!=SsssSaveResult::ok){
            fprintf(stderr,"SSSS_SAVE_READ_MISS name=%s status=%d\n",name.c_str(),int(result));return;
        }
        n=uint32_t(std::min<size_t>(n,b.size()));if(n)memcpy(gm_ptr(data),b.data(),n);set_eax(c,n);
        fprintf(stderr,"SSSS_SAVE_READ_VERIFIED name=%s bytes=%u\n",name.c_str(),n);
    }catch(...){fprintf(stderr,"SSSS_SAVE_READ_EXCEPTION\n");set_eax(c,0);}
}
void ssss_save_exists(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{std::string n;SsssSaveBytes b;if(ssss_save_ready(c)&&ssss_save_name(arg(c,0),n)&&ssss_save_store->read(n,b)==SsssSaveResult::ok)set_eax(c,1);}catch(...){}
}
void ssss_save_size(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{std::string n;SsssSaveBytes b;if(ssss_save_ready(c)&&ssss_save_name(arg(c,0),n)&&ssss_save_store->read(n,b)==SsssSaveResult::ok)set_eax(c,uint32_t(b.size()));}catch(...){}
}
void ssss_save_count(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{uint64_t n;uint32_t count;if(ssss_save_ready(c)&&ssss_save_stats(n,count))set_eax(c,count);}catch(...){}
}
void ssss_save_quota(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    uint32_t total=arg(c,0),available=arg(c,1);
    if(!ssss_save_ready(c)||!ssss_save_span(total,4)||!ssss_save_span(available,4))return;
    wr32(total,0);wr32(available,0);
    try{
        uint64_t used=0;uint32_t count=0;std::error_code ec;
        if(!ssss_save_stats(used,count))return;
        auto space=sf::space(ssss_save_root,ec);if(ec)return;
        uint64_t left=used>=ssss_save_limit?0:ssss_save_limit-used;
        wr32(total,ssss_save_limit);wr32(available,uint32_t(std::min<uint64_t>(left,space.available)));set_eax(c,1);
    }catch(...){}
}
void ssss_save_cloud_disabled(X86*c){std::lock_guard<std::mutex> l(ssss_save_mutex);(void)ssss_save_ready(c);set_eax(c,0);}
const char* ssss_save_slot(unsigned i){
    switch(i){case 0:return "FileWrite";case 1:return "FileRead";case 10:return "FileExists";
        case 12:return "GetFileSize";case 15:return "GetFileCount";case 17:return "GetQuota";
        case 18:return "IsCloudEnabledForAccount";case 19:return "IsCloudEnabledForApp";
        default:return nullptr;}
}
void ssss_save_accessor(X86*c){
    std::lock_guard<std::mutex> l(ssss_save_mutex);set_eax(c,0);
    try{
        uint64_t gen=mem_generation();
        if(gen!=ssss_save_generation){ssss_save_reset_locked();ssss_save_generation=gen;}
        if(ssss_save_object){set_eax(c,ssss_save_object);return;}
        char user[4096]={};const char* override_root=std::getenv("SSSS_LOCAL_SAVE_TEST_ROOT");
        if(override_root&&*override_root)ssss_save_root=override_root;
        else{
            if(os_user_data_dir("SSSS2iOS",user,sizeof user)!=0||!*user){
                fprintf(stderr,"SSSS_SAVE_ROOT_FAILED no user data directory\n");return;
            }
            const std::string previous=std::string(user)+"/local-saves";
            const char* visible=std::getenv("SSSS_LOCAL_SAVE_ROOT");
            ssss_save_root=(visible&&*visible)?visible:previous;
            std::error_code ec;sf::create_directories(ssss_save_root,ec);
            if(ec||!ssss_save_migrate(previous,ssss_save_root)){
                fprintf(stderr,"SSSS_SAVE_MIGRATION_FALLBACK: retaining legacy directory\n");
                ssss_save_root=previous;
            }
        }
        if(!sf::path(ssss_save_root).is_absolute())return;
        std::error_code ec;sf::create_directories(ssss_save_root,ec);
        if(ec){fprintf(stderr,"SSSS_SAVE_ROOT_FAILED %s\n",ec.message().c_str());return;}
        auto store=std::make_unique<SsssSaveStore>(ssss_save_root);
        fprintf(stderr,"SSSS_SAVE_ROOT_ACTIVE %s\n",ssss_save_root.c_str());
        uint32_t obj=heap_alloc(4+ssss_save_slots*4,true);if(!obj)return;
        uint32_t vt=obj+4;
        for(unsigned i=0;i<ssss_save_slots;++i){
            const char* name=ssss_save_slot(i);char unsupported[40];
            if(!name){snprintf(unsupported,sizeof unsupported,"UnavailableSlot%u",i);name=unsupported;}
            uint32_t t=imports_resolve(ssss_save_dll,name);
            if(!t)t=imports_alloc_trampoline(ssss_save_dll,name,nullptr,ARGC_UNKNOWN);
            if(!t){heap_free(obj);return;}
            wr32(vt+4*i,t);
        }
        wr32(obj,vt);ssss_save_store=std::move(store);ssss_save_object=obj;
        fprintf(stderr,"SSSS_LOCAL_STORAGE_READY: local files, no cloud or provider\n");fflush(stderr);
        set_eax(c,obj);
    }catch(...){set_eax(c,0);}
}
}
void ssss_local_storage_init(){
    static const ImportShim shims[]={
        {"steam_api.dll","SteamRemoteStorage",ARGC_CDECL,ssss_save_accessor},
        {ssss_save_dll,"FileWrite",3,ssss_save_write},{ssss_save_dll,"FileRead",3,ssss_save_read},
        {ssss_save_dll,"FileExists",1,ssss_save_exists},{ssss_save_dll,"GetFileSize",1,ssss_save_size},
        {ssss_save_dll,"GetFileCount",0,ssss_save_count},{ssss_save_dll,"GetQuota",2,ssss_save_quota},
        {ssss_save_dll,"IsCloudEnabledForAccount",0,ssss_save_cloud_disabled},
        {ssss_save_dll,"IsCloudEnabledForApp",0,ssss_save_cloud_disabled}
    };
    imports_register(shims,sizeof shims/sizeof shims[0]);
}
