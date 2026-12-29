#include "cpu.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
/* The exact archive CPU ABI, with synthetic guest stack/TEB/cookie memory. */
uint32_t g_image_delta;
static uint8_t arena[0x8000];
static uint32_t cookie=0x17263948;
void *ssss_guest_ptr(uint32_t a,size_t n){
    if(a==0x01ed6da0u&&n<=4)return &cookie;
    if(a<0x10000u||a-0x10000u>sizeof arena||n>sizeof arena-(a-0x10000u))abort();
    return arena+(a-0x10000u);
}
void *ssss_guest_atomic32(uint32_t a){return ssss_guest_ptr(a,4);}
#include "ssss_cpu_candidates.inc"
#define SP 0x16000u
#define TEB 0x11000u
#define OUT 0x12000u
static CPU fresh(void){
    CPU c={0};c.esp=SP;c.fs_base=TEB;c.ebx=0x11;c.ebp=0x22;c.esi=0x33;c.edi=0x44;
    wr32(TEB,UINT32_MAX);wr32(SP,0x401234);
    return c;
}
static void preserved(CPU*c){
    assert(c->esp==SP+4&&c->ebx==0x11&&c->ebp==0x22&&c->esi==0x33&&c->edi==0x44);
    assert(rd32(TEB)==UINT32_MAX);
}
int main(void){
    for(unsigned j=0;j<5;j++){
        uint32_t leaf=(uint32_t[]){0,1,7,0x80000000u,0x80000001u}[j];
        CPU c=fresh(),expected=fresh();expected.eax=leaf;ssss_cpuid(&expected);
        wr32(SP+4,leaf);wr32(SP+8,OUT);
        SSSS_cpu_004FC960(&c);
        assert((c.eax&255)==1);preserved(&c);
        assert(rd32(OUT)==expected.eax&&rd32(OUT+4)==expected.ebx&&rd32(OUT+8)==expected.ecx&&rd32(OUT+12)==expected.edx);
        c=fresh();wr32(SP+4,leaf);
        for(unsigned i=0;i<4;i++)wr32(SP+8+i*4,OUT+4*i);
        SSSS_cpu_009CDC90(&c);preserved(&c);
        assert(rd32(OUT)==expected.eax&&rd32(OUT+4)==expected.ebx&&rd32(OUT+8)==expected.ecx&&rd32(OUT+12)==expected.edx);
    }
    CPU c=fresh();c.eax=0;ssss_cpuid(&c);
    assert(c.eax==1&&c.ebx==0x6f636552u&&c.edx==0x5043706du&&c.ecx==0x20202055u);
    c.eax=1;ssss_cpuid(&c);assert(c.ecx==0&&c.edx==0);
    uint64_t last=0;
    for(unsigned i=0;i<100;i++){
        c=fresh();SSSS_cpu_009E9AC0(&c);preserved(&c);
        uint64_t now=((uint64_t)c.edx<<32)|c.eax;assert(now&&now>=last);last=now;
    }
    puts("SSSS_CPU_QUERY_ABI_OK: both original CPUID wrappers, 5 leaves each, 100 monotonic timestamp calls; stack, nonvolatile registers and TEB preserved");
    return 0;
}
