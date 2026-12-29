#include "runtime/imports.h"
#include "wire.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/wait.h>
#include <unistd.h>
extern "C" void ssss_bridge_enter(X86*,uint32_t);
static uint8_t arena[GUEST_SIZE];uint8_t*g_mem=arena;
static constexpr uint32_t BASE=0x18000,RET=0x12345,LOCALE=0x1f000,INIT_E=0x1f010,INIT=0x1f020,STEAM=0x1f030,OTHER=0x1f040;
static unsigned checks;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"INIT FAIL %d %s\n",__LINE__,#x);abort();}}while(0)
bool imports_is_trampoline(uint32_t a){return a>=LOCALE&&a<=OTHER;}
const char*imports_describe(uint32_t a){
    switch(a){case LOCALE:return "msvcr100.dll!_create_locale";case INIT_E:return "msvcr100.dll!_initterm_e";case INIT:return "msvcr100.dll!_initterm";case STEAM:return "steam_api.dll!SteamAPI_Init";default:return "steam_api.dll!SteamUser";}
}
uint8_t imports_argc(uint32_t){return ARGC_CDECL;}
extern "C" int ssss_import_class(uint32_t a){return a<STEAM?1:0;}
bool imports_dispatch(X86*c,uint32_t a){
    if(a>=STEAM)abort();
    c->r[R_EAX]=a==LOCALE?123:0;c->eip=rd32(c->r[R_ESP]);c->r[R_ESP]+=4;return true;
}
extern "C" int ssss_aot_has(uint32_t){return 0;}
extern "C" void ssss_aot_enter(Wire*,uint32_t){abort();}
static void call(X86&c,uint32_t a){
    c.r[R_ESP]=BASE;wr32(BASE,RET);ssss_bridge_enter(&c,a);
    CHECK(c.r[R_ESP]==BASE+4&&c.eip==RET);
}
static void startup(X86&c){call(c,LOCALE);call(c,INIT_E);call(c,INIT);}
int main(){
    setenv("SSSS_PROBE_BEYOND_CRT","1",1);
    pid_t p=fork();CHECK(p>=0);
    if(p==0){X86 c{};startup(c);call(c,STEAM);_exit(99);}
    int status=0;CHECK(waitpid(p,&status,0)==p&&WIFEXITED(status)&&WEXITSTATUS(status)==42);
    setenv("SSSS_PROBE_INIT_UNAVAILABLE","1",1);
    X86 c{};startup(c);c.r[R_EAX]=0xffffffffu;c.r[R_EBX]=0x7654;
    call(c,STEAM);CHECK(c.r[R_EAX]==0&&c.r[R_EBX]==0x7654);
    call(c,STEAM);CHECK(c.r[R_EAX]==0);
    p=fork();CHECK(p>=0);
    if(p==0){call(c,OTHER);_exit(99);}
    CHECK(waitpid(p,&status,0)==p&&WIFEXITED(status)&&WEXITSTATUS(status)==42);
    printf("SSSS_INIT_UNAVAILABLE_ABI_TESTS %u 0\n",checks);return 0;
}
