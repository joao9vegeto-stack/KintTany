// Local UI degradation only, historical Friends014 x86 ABI.
// No account, identity, relationship, session, ownership or network state.
static std::mutex ssss_social_mutex;
static uint64_t ssss_social_gen=~uint64_t(0);
static uint32_t ssss_social_obj=0,ssss_social_empty=0;
static constexpr const char* ssss_social_dll="ssss.localsocial";
static constexpr unsigned ssss_social_slots=64;
static void ssss_social_reset(){
    std::lock_guard<std::mutex> lock(ssss_social_mutex);
    if(ssss_social_gen==mem_generation()&&ssss_social_obj&&heap_owns(ssss_social_obj))
        heap_free(ssss_social_obj);
    ssss_social_obj=ssss_social_empty=0;
}
static void ssss_social_validate(X86*c){
    if(ssss_social_gen!=mem_generation()||!ssss_social_obj||
       c->r[R_ECX]!=ssss_social_obj||!gm_valid(ssss_social_obj,4)){
        fprintf(stderr,"SSSS_LOCAL_SOCIAL_INVALID_THIS\n");fflush(stderr);abort();
    }
}
static void ssss_social_no_name(X86*c){
    std::lock_guard<std::mutex> lock(ssss_social_mutex);
    ssss_social_validate(c);
    // No Steam persona is available. Stable empty UTF-8 string, not an identity.
    set_eax(c,ssss_social_empty);
}
static void ssss_social_no_membership(X86*c){
    std::lock_guard<std::mutex> lock(ssss_social_mutex);
    ssss_social_validate(c);set_eax(c,0);
}
static void ssss_social_overlay_unavailable(X86*c){
    std::lock_guard<std::mutex> lock(ssss_social_mutex);
    ssss_social_validate(c);
    // No overlay or invite service, and no synthetic callback.
    fprintf(stderr,"SSSS_SOCIAL_OVERLAY_UNAVAILABLE\n");
    set_eax(c,0);
}
static const char* ssss_social_name(unsigned i){
    switch(i){
        case 0:return "GetPersonaName";
        case 7:return "GetFriendPersonaName";
        case 20:return "IsUserInSource";
        case 23:return "ActivateGameOverlayToUser";
        case 27:return "ActivateGameOverlayInviteDialog";
        default:return nullptr;
    }
}
static void ssss_social_accessor(X86*c){
    std::lock_guard<std::mutex> lock(ssss_social_mutex);
    uint64_t g=mem_generation();
    if(g!=ssss_social_gen){
        ssss_social_gen=g;ssss_social_obj=ssss_social_empty=0;
    }
    if(!ssss_social_obj){
        const uint32_t p=heap_alloc(4+4*ssss_social_slots+4,true);
        if(!p){set_eax(c,0);return;}
        const uint32_t vt=p+4,empty=vt+4*ssss_social_slots;
        for(unsigned i=0;i<ssss_social_slots;++i){
            const char* name=ssss_social_name(i);
            char unsupported[40];
            if(!name){
                snprintf(unsupported,sizeof unsupported,"UnavailableSlot%u",i);
                name=unsupported;
            }
            uint32_t t=imports_resolve(ssss_social_dll,name);
            if(!t)t=imports_alloc_trampoline(ssss_social_dll,name,nullptr,ARGC_UNKNOWN);
            if(!t){heap_free(p);set_eax(c,0);return;}
            wr32(vt+4*i,t);
        }
        wr32(p,vt);wr8(empty,0);
        ssss_social_obj=p;ssss_social_empty=empty;
        fprintf(stderr,"SSSS_LOCAL_SOCIAL_READY: names unavailable, no membership or overlay; authentication unchanged\n");
        fflush(stderr);
    }
    set_eax(c,ssss_social_obj);
}
void ssss_local_social_init(){
    static const ImportShim table[]={
        {"steam_api.dll","SteamFriends",ARGC_CDECL,ssss_social_accessor},
        {ssss_social_dll,"GetPersonaName",0,ssss_social_no_name},
        {ssss_social_dll,"GetFriendPersonaName",2,ssss_social_no_name},
        {ssss_social_dll,"IsUserInSource",4,ssss_social_no_membership},
        {ssss_social_dll,"ActivateGameOverlayToUser",3,ssss_social_overlay_unavailable},
        {ssss_social_dll,"ActivateGameOverlayInviteDialog",2,ssss_social_overlay_unavailable}
    };
    imports_register(table,sizeof table/sizeof table[0]);
}
