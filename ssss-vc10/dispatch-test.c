#include "cpu.h"
#include "wire.h"
#include "checkpoint.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define BASE 0x10000u
#define TEB 0x10100u
#define BUF 0x10200u
#define LONGJMP 0x1ff00000u
#define NORMAL 0x1ff00010u
static uint8_t memory[0x4000];
static unsigned checks,host_calls;
#define CHECK(x) do{++checks;if(!(x)){fprintf(stderr,"check failed: %s\n",#x);abort();}}while(0)
int ssss_guest_range_valid(uint32_t a,size_t n){return a>=BASE && a-BASE<=sizeof memory && n<=sizeof memory-(a-BASE);}
void* ssss_guest_ptr(uint32_t a,size_t n){if(!ssss_guest_range_valid(a,n))abort();return memory+(a-BASE);}
void* ssss_guest_atomic32(uint32_t a){return ssss_guest_ptr(a,4);}
int ssss_host_is_import(uint32_t a){return a==LONGJMP||a==NORMAL;}
int ssss_host_is_vc10_longjmp(uint32_t a){return a==LONGJMP;}
void ssss_host_import(Wire*w,uint32_t a){CHECK(a==NORMAL);++host_calls;w->r[0]=123;w->r[4]+=4;}
void dispatch(CPU*,uint32_t);
void L_0089AB90(CPU*c){(void)c;abort();}
void L_0089FA20(CPU*c){(void)c;abort();}
void L_00401000(CPU*c){c->eax=42;}
void SSSS_candidate_0089FA20(CPU*c){c->eax=99;}
void SSSS_candidate_0089AB90(CPU*c){
    SsssCheckpoint *const p=ssss_checkpoint_enter(c);
    if(setjmp(*ssss_checkpoint_arm_vc10(p,c,BUF,0,0x89abac,rd32,wr32))==0){
        c->esp-=4;dispatch(c,NORMAL);
        CHECK(c->eax==123);
        c->esp-=12;
        wr32(c->esp,0x400123);wr32(c->esp+4,BUF);wr32(c->esp+8,0);
        c->ebx=99;c->ebp=99;c->esi=99;c->edi=99;
        dispatch(c,LONGJMP);abort();
    }else{
        ssss_checkpoint_resume(p,c);
        CHECK(c->eax==1 && c->esp==0x12000);
        CHECK(c->ebx==10 && c->ebp==20 && c->esi==30 && c->edi==40);
    }
    ssss_checkpoint_leave(p);
    c->esp+=4;
}
int main(void){
    Wire w={0};w.fs=TEB;w.r[3]=10;w.r[4]=0x12000;w.r[5]=20;w.r[6]=30;w.r[7]=40;
    wr32(TEB,UINT32_MAX);
    CHECK(ssss_aot_has(0x89ab90) && ssss_aot_has(0x89fa20));
    ssss_aot_enter(&w,0x89ab90);
    CHECK(w.r[0]==1 && w.r[4]==0x12004 && host_calls==1);
    ssss_aot_enter(&w,0x89fa20);CHECK(w.r[0]==99);
    ssss_aot_enter(&w,0x401000);CHECK(w.r[0]==42);
    printf("SSSS_VC10_DISPATCH_INTEGRATION_OK %u\n",checks);return 0;
}
