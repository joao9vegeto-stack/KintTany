
// Only release resources of the local compatibility adapter. There is no
// connected Steam client, no ownership/session state, no synthetic events.
static void ssss_local_shutdown(X86*c){
    {
        std::lock_guard<std::mutex> lock(ssss_utils_mutex);
        if(ssss_utils_generation==mem_generation()&&ssss_utils_object&&heap_owns(ssss_utils_object))
            heap_free(ssss_utils_object);
        ssss_utils_object=ssss_utils_country=ssss_utils_language=0;
        ssss_utils_overlay_position=0;
    }
    {
        std::lock_guard<std::mutex> lock(ssss_callback_mutex);
        ssss_callback_reset();
        ssss_callbacks.clear();
        ssss_results.clear();
    }
    ssss_crash_reset();
    ssss_crash_comment.clear();
    fprintf(stderr,"SSSS_LOCAL_SHUTDOWN: local resources released; provider unavailable\n");
    fflush(stderr);
    set_eax(c,0);
}
void ssss_local_shutdown_init(){
    static const ImportShim entry={"steam_api.dll","SteamAPI_Shutdown",ARGC_CDECL,ssss_local_shutdown};
    imports_register(&entry,1);
}
