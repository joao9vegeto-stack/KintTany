#pragma once
#include <stdint.h>
#include <math.h>
/* Keep the original native CPU layout. The upper half of its status word
 * stores the guest control word XOR reset. The low half remains status.
 * This corrects integer conversion of existing double values, not ext80. */
static inline uint16_t ssss_cw(const CPU*c){return (uint16_t)((c->fpu_sw>>16)^0x037fu);}
static inline void ssss_set_cw(CPU*c,uint16_t v){c->fpu_sw=(c->fpu_sw&0xffffu)|((uint32_t)(v^0x037fu)<<16);}
/* Precision control 00 is single. Rounding one double add, subtract,
 * multiply, divide or square root of single operands to float yields the
 * correctly rounded single result. Other settings keep double. */
static inline double ssss_pc(const CPU*c,double x){return (ssss_cw(c)&0x0300u)?x:(double)(float)x;}
static inline double ssss_round_x87(double x,unsigned mode){
    if(!isfinite(x)||x==0.0)return x;
    if(mode==1)return floor(x);
    if(mode==2)return ceil(x);
    if(mode==3)return trunc(x);
    double f=floor(x),d=x-f;
    double q=d>0.5||(d==0.5&&fmod(fabs(f),2.0)==1.0)?f+1.0:f;
    return q==0.0?copysign(0.0,x):q;
}
static inline uint64_t ssss_fist_bits(CPU*c,double v,unsigned bits,int truncate){
    double q=ssss_round_x87(v,truncate?3u:(ssss_cw(c)>>10)&3u);
    double limit=ldexp(1.0,(int)bits-1);
    c->fpu_sw&=~0x0200u;
    if(!isfinite(q)||q< -limit||q>=limit){c->fpu_sw|=1u;return UINT64_C(1)<<(bits-1);}
    if(q!=v)c->fpu_sw|=0x20u;
    if(fabs(q)>fabs(v))c->fpu_sw|=0x0200u;
    return (uint64_t)(int64_t)q;
}
static inline void ssss_fist_store(CPU*c,uint32_t addr,unsigned bits,int truncate){
    uint64_t v=ssss_fist_bits(c,*fst(c,0),bits,truncate);
    if(bits==16)wr16(addr,(uint16_t)v);else if(bits==32)wr32(addr,(uint32_t)v);else wr64(addr,v);
}
