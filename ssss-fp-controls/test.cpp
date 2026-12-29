#include "runtime/imports.h"
#include "wire.h"
#include <cstdio>
#include <cstdlib>
extern "C" void ssss_bridge_enter(X86*,uint32_t);
static uint8_t arena[GUEST_SIZE];uint8_t*g_mem=arena;
static constexpr uint32_t BASE=0x18000,TEB=0x16000,IMP=0x1f000,NATIVE=0x11000,RET=0x12345;
static unsigned checks;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"FP FAIL line %d: %s\n",__LINE__,#x);abort();}}while(0)
bool imports_is_trampoline(uint32_t a){return a==IMP;}
const char*imports_describe(uint32_t){return "tests.dll!control";}
uint8_t imports_argc(uint32_t){return ARGC_CDECL;}
extern "C" int ssss_import_class(uint32_t){return 1;}
extern "C" int ssss_aot_has(uint32_t a){return a==NATIVE;}
static unsigned depth;
bool imports_dispatch(X86*c,uint32_t){
    uint32_t command=c->r[R_EAX];
    switch(command){
        case 1: c->fpu_cw=0x077f;c->mxcsr_xor=0x2000;break;
        case 2: c->r[R_EDX]=c->fpu_cw;c->r[R_EAX]=c->mxcsr_xor;break;
        case 3:{
            X86 nested=*c;nested.r[R_ESP]-=32;wr32(nested.r[R_ESP],RET);
            ++depth;ssss_bridge_enter(&nested,NATIVE);--depth;
            CHECK(nested.fpu_cw==0x0b7f&&nested.mxcsr_xor==0x4000);
            // A nested guest execution on the same live context passes its
            // FP result back through the owner, not unrelated registers.
            c->fpu_cw=nested.fpu_cw;c->mxcsr_xor=nested.mxcsr_xor;
            break;}
        case 4:c->fpu_cw=0x0b7f;c->mxcsr_xor=0x4000;break;
        default:abort();
    }
    c->eip=rd32(c->r[R_ESP]);c->r[R_ESP]+=4;return true;
}
static void call(Wire*w,uint32_t command){
    uint32_t sp=w->r[R_ESP];wr32(sp,RET);w->r[R_EAX]=command;
    ssss_host_import(w,IMP);CHECK(w->r[R_ESP]==sp+4&&w->eip==RET);
    w->r[R_ESP]=sp;
}
extern "C" void ssss_aot_enter(Wire*w,uint32_t){
    if(depth){call(w,2);CHECK(w->r[R_EDX]==0x077f&&w->r[R_EAX]==0x2000);call(w,4);}
    else{
        call(w,2);CHECK(w->r[R_EDX]==0x037f&&w->r[R_EAX]==0);
        call(w,1);call(w,2);CHECK(w->r[R_EDX]==0x077f&&w->r[R_EAX]==0x2000);
        Wire other=*w;other.fs=TEB+0x100;call(&other,2);
        CHECK(other.r[R_EDX]==0x037f&&other.r[R_EAX]==0);
        call(&other,4);call(w,2);CHECK(w->r[R_EDX]==0x077f&&w->r[R_EAX]==0x2000);
        call(w,3);call(w,2);CHECK(w->r[R_EDX]==0x0b7f&&w->r[R_EAX]==0x4000);
    }
    w->r[R_ESP]+=4;
}
int main(){
    X86 c{};c.r[R_ESP]=BASE;c.fs_base=TEB;c.fpu_cw=0x37f;c.fpu_tag=0xffff;
    wr32(BASE,RET);ssss_bridge_enter(&c,NATIVE);
    CHECK(c.fpu_cw==0x0b7f&&c.mxcsr_xor==0x4000&&c.r[R_ESP]==BASE+4);
    Wire direct{};direct.fs=TEB;direct.r[R_ESP]=BASE;call(&direct,2);
    CHECK(direct.r[R_EDX]==0x37f&&direct.r[R_EAX]==0);
    printf("SSSS_FP_CONTROL_TESTS %u 0\n",checks);return 0;
}
