#include <stdio.h>
#include <stdlib.h>
#include "checkpoint.h"
static CPU cpu, other;
static int checks;
#define CHECK(x) do { ++checks; if(!(x)){fprintf(stderr,"failed: %s\n",#x);abort();}}while(0)
static void nested(void) {
    SsssCheckpoint *const s=ssss_checkpoint_enter(&cpu);
    if(setjmp(*ssss_checkpoint_arm(s,&cpu,2))==0) {
        CHECK(!ssss_checkpoint_test_transfer(&other,1,1));
        cpu.fs_base=99;
        CHECK(!ssss_checkpoint_test_transfer(&cpu,1,1));
        cpu.fs_base=8;
        cpu.esp=99; cpu.ebp=99; cpu.ebx=99; cpu.esi=99; cpu.edi=99;
        ssss_checkpoint_test_transfer(&cpu,1,0); abort();
    }
    abort();
}
int main(void) {
    cpu.fs_base=8;cpu.esp=10;cpu.ebp=20;cpu.ebx=30;cpu.esi=40;cpu.edi=50;
    CHECK(!ssss_checkpoint_test_transfer(&cpu,1,1));
    SsssCheckpoint *const s=ssss_checkpoint_enter(&cpu);
    if(setjmp(*ssss_checkpoint_arm(s,&cpu,1))==0) {
        nested();abort();
    } else {
        ssss_checkpoint_resume(s,&cpu);
        CHECK(cpu.eax==1 && cpu.esp==10 && cpu.ebp==20);
        CHECK(cpu.ebx==30 && cpu.esi==40 && cpu.edi==50);
        CHECK(!ssss_checkpoint_test_transfer(&cpu,2,5));
    }
    /* Second call in the same owning function rearms the record. */
    if(setjmp(*ssss_checkpoint_arm(s,&cpu,3))==0) {
        CHECK(!ssss_checkpoint_test_transfer(&cpu,1,1));
        ssss_checkpoint_test_transfer(&cpu,3,-7);abort();
    } else {
        ssss_checkpoint_resume(s,&cpu);
        CHECK(cpu.eax==(uint32_t)-7);
    }
    ssss_checkpoint_leave(s);
    CHECK(!ssss_checkpoint_test_transfer(&cpu,3,1));
    printf("SSSS_CHECKPOINT_ABI_TESTS %d 0\n",checks);
}
