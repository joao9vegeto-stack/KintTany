#include "checked.h"
#include <string.h>
static unsigned checks;
static unsigned reads;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"FAIL %u %s\n",__LINE__,#x);return 1;}}while(0)
#define BASE 0x10000u
#define STACK 0x11000u
#define TEB 0x10100u
#define BUF 0x10200u
#define FRAME 0x10300u
static uint8_t memory[8192];
int ssss_guest_range_valid(uint32_t a,size_t n){
    return a>=BASE&&a-BASE<=sizeof memory&&n<=sizeof memory-(a-BASE);
}
void *ssss_guest_ptr(uint32_t a,size_t n){
    ++reads;
    if(!ssss_guest_range_valid(a,n))abort();
    return memory+(a-BASE);
}
int main(void){
    CPU c={0};c.esp=STACK;c.fs_base=TEB;
    uint32_t key=0;
    wr32(STACK,BUF);wr32(STACK+4,0);wr32(TEB,FRAME);wr32(FRAME+12,3);
    CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_OK&&key==BUF);
    unsigned before=reads;c.esp=1;
    CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_STACK&&reads==before);
    c.esp=UINT32_MAX-2;CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_STACK);
    c.esp=STACK;
    wr32(STACK,BASE+sizeof memory-40);CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_BUFFER);
    wr32(STACK,UINT32_MAX-31);CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_BUFFER);
    wr32(STACK,BUF);wr32(STACK+4,1);CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_VARARGS);
    wr32(STACK+4,0);c.fs_base=UINT32_MAX-1;CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_TEB);
    c.fs_base=TEB;wr32(TEB,BASE+sizeof memory-8);CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_SEH);
    wr32(TEB,UINT32_MAX);CHECK(ssss_arm_validate(&c,&key)==SSSS_ARM_OK);
    wr32(TEB,FRAME);wr32(BUF+60,0xabcd);
    SsssCheckpoint *const p=ssss_checkpoint_enter(&c);
    if(setjmp(*ssss_checked_arm(p,&c,0x401000))!=0)abort();
    CHECK(rd32(BUF+20)==0x401000&&rd32(BUF+24)==FRAME&&rd32(BUF+28)==3);
    CHECK(rd32(BUF+60)==0xabcd);
    ssss_checkpoint_leave(p);
    printf("SSSS_VC10_CHECKED_ARM_OK %u\n",checks);return 0;
}
