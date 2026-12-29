#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "checkpoint.h"
static CPU cpu;
static uint32_t mem[4096];
static unsigned checks;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"failed: %s\n",#x);abort();}}while(0)
#define BASE 0x10000u
#define TEB 0x10100u
#define BUF 0x10200u
#define INNER 0x10300u
#define FRAME 0x10400u
static uint32_t read32(uint32_t a){if(a<BASE || a-BASE>=sizeof mem || (a&3u))abort();return mem[(a-BASE)/4u];}
static void write32(uint32_t a,uint32_t v){if(a<BASE || a-BASE>=sizeof mem || (a&3u))abort();mem[(a-BASE)/4u]=v;}
static void nested(void){
    SsssCheckpoint *const p=ssss_checkpoint_enter(&cpu);
    if(setjmp(*ssss_checkpoint_arm_vc10(p,&cpu,INNER,0,0x89fc0f,read32,write32))==0){
        CHECK(read32(INNER+20)==0x89fc0f);
        ssss_checkpoint_barrier_enter();
        CHECK(!ssss_checkpoint_try_longjmp(&cpu,BUF,7,read32));
        ssss_checkpoint_barrier_leave();
        write32(FRAME+12,9);
        CHECK(!ssss_checkpoint_try_longjmp(&cpu,BUF,7,read32));
        write32(FRAME+12,3);
        write32(BUF+20,0);
        CHECK(!ssss_checkpoint_try_longjmp(&cpu,BUF,7,read32));
        write32(BUF+20,0x89abac);
        cpu.esp=0x10900;cpu.ebp=1;cpu.ebx=2;cpu.edi=3;cpu.esi=4;
        ssss_checkpoint_try_longjmp(&cpu,BUF,0,read32);abort();
    }
    abort();
}
int main(void){
    cpu.fs_base=TEB;cpu.esp=0x10800;cpu.ebp=0x10820;cpu.ebx=10;cpu.edi=20;cpu.esi=30;
    write32(TEB,FRAME);write32(FRAME+12,3);write32(BUF+40,0xabcdu);
    SsssCheckpoint *const p=ssss_checkpoint_enter(&cpu);
    if(setjmp(*ssss_checkpoint_arm_vc10(p,&cpu,BUF,0,0x89abac,read32,write32))==0){
        CHECK(read32(BUF)==0x10820 && read32(BUF+4)==10);
        CHECK(read32(BUF+8)==20 && read32(BUF+12)==30);
        CHECK(read32(BUF+16)==0x107fc && read32(BUF+20)==0x89abac);
        CHECK(read32(BUF+24)==FRAME && read32(BUF+28)==3);
        CHECK(read32(BUF+32)==0x56433230u && read32(BUF+36)==0 && read32(BUF+40)==0xabcd);
        nested();abort();
    }else{
        ssss_checkpoint_resume(p,&cpu);
        CHECK(cpu.eax==1 && cpu.esp==0x10800 && cpu.ebp==0x10820);
        CHECK(cpu.ebx==10 && cpu.edi==20 && cpu.esi==30);
        CHECK(!ssss_checkpoint_try_longjmp(&cpu,INNER,1,read32));
    }
    ssss_checkpoint_leave(p);
    CHECK(!ssss_checkpoint_try_longjmp(&cpu,BUF,1,read32));
    puts("SSSS_VC10_GUEST_BUFFER_OK");
    printf("SSSS_VC10_GUEST_TESTS %u 0\n",checks);
    return 0;
}
