
// Full Microsoft RTTI grammar via the pinned LLVM demangler, built as
// source into the host; no subprocess, network, or host ABI object pointers.
struct SsssTypeCache{uint32_t root,buffer;};
static std::mutex ssss_type_lock;
static uint64_t ssss_type_generation=~uint64_t(0);
static std::map<uint32_t,SsssTypeCache> ssss_type_cache;
static void ssss_type_reset(){
    auto g=mem_generation();
    if(g!=ssss_type_generation){ssss_type_cache.clear();ssss_type_generation=g;}
}
static void ssss_type_forget(uint32_t obj){
    std::lock_guard<std::mutex> lock(ssss_type_lock);ssss_type_reset();ssss_type_cache.erase(obj);
}
static void ssss_type_name(X86*c){
    uint32_t obj=c->r[R_ECX],root=arg(c,0);
    memory(obj,9,"invalid type_info receiver");
    if(root)memory(root,4,"invalid type_info root");
    std::lock_guard<std::mutex> lock(ssss_type_lock);ssss_type_reset();
    if(rd32(obj+4)){set_eax(c,rd32(obj+4));return;}
    std::string raw=gm_str(obj+8,2048);
    if(raw.empty()||raw.size()>=2048||raw[0]!='.'){set_eax(c,0);return;}
    size_t consumed=0;int status=0;
    char* result=llvm::microsoftDemangle(raw,&consumed,&status);
    if(!result||status!=0||consumed!=raw.size()){std::free(result);set_eax(c,0);return;}
    std::string name(result);std::free(result);
    const std::string suffix=" \x60RTTI Type Descriptor Name'";
    if(name.size()<=suffix.size()||name.compare(name.size()-suffix.size(),suffix.size(),suffix)!=0){set_eax(c,0);return;}
    name.resize(name.size()-suffix.size());
    while(!name.empty()&&name.back()==' ')name.pop_back();
    if(name.empty()||name.size()>65536){set_eax(c,0);return;}
    uint32_t p=heap_alloc(uint32_t(name.size()+1),true);
    if(!p){set_eax(c,0);return;}
    memcpy(gm_ptr(p),name.c_str(),name.size()+1);
    wr32(obj+4,p);ssss_type_cache[obj]={root,p};set_eax(c,p);
}
static void ssss_type_cleanup(X86*c){
    uint32_t root=arg(c,0);
    std::lock_guard<std::mutex> lock(ssss_type_lock);ssss_type_reset();
    for(auto it=ssss_type_cache.begin();it!=ssss_type_cache.end();){
        if(it->second.root!=root){++it;continue;}
        uint32_t obj=it->first,p=it->second.buffer;
        // Destructors remove entries before freeing. Check the field still
        // belongs to this allocation to avoid freeing replaced cache data.
        if(gm_valid(obj,8)&&rd32(obj+4)==p){
            wr32(obj+4,0);if(heap_owns(p))heap_free(p);
        }
        it=ssss_type_cache.erase(it);
    }
}
