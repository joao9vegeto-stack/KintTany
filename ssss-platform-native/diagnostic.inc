
// Native local diagnostics only. These exports are not authorization APIs.
// Do not call Steam, send reports over the network, or claim a Windows minidump
// has been produced. The app's existing stderr sink persists the report.
#include "ssss-platform-native/crash.hpp"
static thread_local std::string ssss_crash_comment;
static thread_local uint64_t ssss_crash_generation=~uint64_t(0);
static void ssss_crash_reset(){
    uint64_t generation=mem_generation();
    if(generation!=ssss_crash_generation){
        ssss_crash_comment.clear();ssss_crash_generation=generation;
    }
}
static bool ssss_crash_valid(uint32_t p,size_t n){return gm_valid(p,n);}
static void ssss_set_dump_comment(X86*c){
    ssss_crash_reset();
    ssss_crash_comment=ssss::platform::comment(arg(c,0),ssss_crash_valid,[](uint32_t a){return rd8(a);});
}
static void ssss_write_dump(X86*c){
    ssss_crash_reset();
    const auto d=ssss::platform::parse(arg(c,0),arg(c,1),arg(c,2),ssss_crash_valid,[](uint32_t a){return rd32(a);});
    fprintf(stderr,"[platform-crash] local report only code=%08x build=%u record_valid=%d record_code=%08x address=%08x flags=%08x params=%u comment=%s\n",
        d.code,d.build,int(d.record_valid),d.record_code,d.address,d.flags,d.parameter_count,ssss_crash_comment.c_str());
    fflush(stderr);
}
void ssss_platform_diagnostic_init(){
    static const ImportShim table[]={
        {"steam_api.dll","SteamAPI_SetMiniDumpComment",ARGC_CDECL,ssss_set_dump_comment},
        {"steam_api.dll","SteamAPI_WriteMiniDump",ARGC_CDECL,ssss_write_dump}
    };
    imports_register(table,sizeof table/sizeof table[0]);
}
