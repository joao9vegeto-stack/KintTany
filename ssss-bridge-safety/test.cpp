#include "runtime/imports.h"
#include "wire.h"
#include <cstdio>
#include <cstdlib>
#include <csignal>
#include <sys/wait.h>
#include <unistd.h>
extern "C" void ssss_bridge_enter(X86*,uint32_t);
static uint8_t arena[GUEST_SIZE];
uint8_t*g_mem=arena;
static unsigned checks=0;
static constexpr uint32_t IMP=0x1f000,NATIVE=0x11000,SP=0x18000,RET=0x12345;
static uint8_t argc_value=2;
static int mode=0;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"FAIL %d %s\n",__LINE__,#x);return 1;}}while(0)
bool imports_is_trampoline(uint32_t a){return a==IMP;}
const char*imports_describe(uint32_t){return "tests.dll!call";}
uint8_t imports_argc(uint32_t){return argc_value;}
extern "C" int ssss_import_class(uint32_t){return 1;}
bool imports_dispatch(X86*c,uint32_t){
    c->eip=rd32(c->r[R_ESP]);c->r[R_ESP]+=argc_value==ARGC_CDECL?4u:4u+4u*argc_value;
    c->r[R_EAX]=42;
    if(mode==1)c->r[R_ESP]+=4;
    if(mode==2)c->eip=0;
    return true;
}
extern "C" int ssss_aot_has(uint32_t a){return a==NATIVE;}
extern "C" void ssss_aot_enter(Wire*w,uint32_t){
    w->r[R_EAX]=99;w->r[R_ESP]+=4;
    if(mode==3)w->r[R_ESP]=0xffffffffu;
}
static bool rejected(int test){
    pid_t p=fork();
    if(p==0){
        X86 c{};c.r[R_ESP]=SP;wr32(SP,RET);mode=0;argc_value=2;
        uint32_t target=IMP;
        switch(test){
        case 0:c.r[R_ESP]=0;break;
        case 1:c.r[R_ESP]=GUEST_SIZE-4;break;
        case 2:argc_value=ARGC_UNKNOWN;break;
        case 3:mode=1;break;
        case 4:mode=2;break;
        case 5:target=NATIVE;mode=3;break;
        case 6:target=NATIVE;c.r[R_ESP]=0xffffffffu;break;
        case 7:g_mem=nullptr;break;
        default:_exit(2);
        }
        ssss_bridge_enter(&c,target);_exit(0);
    }
    if(p<0)return false;
    int status=0;return waitpid(p,&status,0)==p&&WIFSIGNALED(status)&&WTERMSIG(status)==SIGABRT;
}
int main(){
    X86 c{};c.r[R_ESP]=SP;wr32(SP,RET);ssss_bridge_enter(&c,IMP);
    CHECK(c.r[R_EAX]==42&&c.eip==RET&&c.r[R_ESP]==SP+12);
    argc_value=ARGC_CDECL;c.r[R_ESP]=SP;ssss_bridge_enter(&c,IMP);
    CHECK(c.r[R_ESP]==SP+4&&c.eip==RET);
    c.r[R_ESP]=SP;ssss_bridge_enter(&c,NATIVE);
    CHECK(c.r[R_EAX]==99&&c.r[R_ESP]==SP+4&&c.eip==RET);
    Wire w{};w.r[R_ESP]=SP;w.r[R_EBX]=77;w.fs=0x16000;
    ssss_host_import(&w,IMP);
    CHECK(w.r[R_EAX]==42&&w.r[R_EBX]==77&&w.fs==0x16000&&w.eip==RET);
    for(int i=0;i<8;++i)CHECK(rejected(i));
    printf("SSSS_BRIDGE_BOUNDS_TESTS %u 0\n",checks);
}
