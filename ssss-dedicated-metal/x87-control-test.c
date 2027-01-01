#include <stdint.h>
#include <stdio.h>
#include <assert.h>
#include <string.h>
typedef struct{uint32_t fpu_sw;double st[8];int fpu_top;}CPU;
static unsigned char mem[16];
static double*fst(CPU*c,int i){return &c->st[(c->fpu_top+i)&7];}
static void wr16(uint32_t a,uint16_t v){memcpy(mem+a,&v,2);}
static void wr32(uint32_t a,uint32_t v){memcpy(mem+a,&v,4);}
static void wr64(uint32_t a,uint64_t v){memcpy(mem+a,&v,8);}
#include "x87-control.h"
/* The engine's sprite frame: stored=n*fps, t=stored/fps-1, 16.16 truncation,
 * then one whole frame of advance. */
static int frame(CPU*c,int n){
    float inv=1.0f/60.0f;double fps=ssss_pc(c,(double)inv*60.0);
    float stored=(float)ssss_pc(c,n*fps);
    float t=(float)ssss_pc(c,ssss_pc(c,stored/fps)-1.0);
    return ((int)((double)t*65536.0)+65536)>>16;
}
static void precision_cases(void){
    CPU c={0};ssss_set_cw(&c,0x007f);
    for(int n=1;n<512;++n)assert(frame(&c,n)==n);
    /* The observed wrong portraits, and names that stayed correct. */
    ssss_set_cw(&c,0x027f);
    assert(frame(&c,2)==1&&frame(&c,17)==16&&frame(&c,1)==1&&frame(&c,5)==5);
    assert(ssss_pc(&c,0.1)==0.1);ssss_set_cw(&c,0x007f);assert(ssss_pc(&c,0.1)==(double)0.1f);
}
int main(void){
    precision_cases();
    CPU c={0};assert(ssss_cw(&c)==0x037f);
    const double values[]={-5.9,-3.5,-2.5,-1.9,-0.5,-0.0,0.0,0.5,1.9,2.5,3.5,5.9,32767.5,32768.0,-32769.0,2147483647.5,2147483648.0,-2147483649.0,0x1p63,-0x1p63,0x1.fffffffffffffp62,NAN,INFINITY,-INFINITY};
    unsigned checks=0;
    for(unsigned mode=0;mode<4;++mode){
        uint16_t cw=(uint16_t)(0x037f|(mode<<10));ssss_set_cw(&c,cw);assert(ssss_cw(&c)==cw);
        for(unsigned i=0;i<sizeof values/sizeof *values;++i){
            double v=values[i];c.st[0]=v;
            for(unsigned bits=16;bits<=64;bits*=2){
                memset(mem,0,sizeof mem);ssss_fist_store(&c,0,bits,0);
#if defined(__i386__) || defined(__x86_64__)
                uint16_t saved;int16_t a16;int32_t a32;int64_t a64;
                __asm__ volatile("fnstcw %0":"=m"(saved));
                __asm__ volatile("fldcw %0"::"m"(cw));
                if(bits==16){__asm__ volatile("fldl %1; fistps %0":"=m"(a16):"m"(v):"st");assert(!memcmp(mem,&a16,2));}
                if(bits==32){__asm__ volatile("fldl %1; fistpl %0":"=m"(a32):"m"(v):"st");assert(!memcmp(mem,&a32,4));}
                if(bits==64){__asm__ volatile("fldl %1; fistpq %0":"=m"(a64):"m"(v):"st");assert(!memcmp(mem,&a64,8));}
                __asm__ volatile("fnclex; fldcw %0"::"m"(saved));
#endif
                ++checks;
            }
            assert(ssss_cw(&c)==cw);
        }
    }
    assert(ssss_round_x87(2.5,0)==2&&ssss_round_x87(3.5,0)==4);
    assert(ssss_round_x87(-1.9,3)==-1&&ssss_round_x87(-1.9,1)==-2);
    assert(signbit(ssss_round_x87(-0.5,0)));
    printf("SSSS_X87_NATIVE_REFERENCE_OK cases=%u\n",checks);return 0;
}
