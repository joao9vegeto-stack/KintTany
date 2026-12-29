#pragma once
/* Portable CPU subset for testing the bridge only. The Mac job uses the
 * actual pinned archive header instead. Guest memory is a checked fixture. */
#include <stdint.h>
#include <stddef.h>
#include <string.h>
typedef struct {
    uint32_t eax,ecx,edx,ebx,esp,ebp,esi,edi,eip,cf,zf,sf,of,pf,af;
    double st[8];int fpu_top;uint32_t xmm[8][4],fpu_sw;
    uint16_t cs,ds,es,fs,gs,ss;uint32_t fs_base;
} CPU;
void* ssss_guest_ptr(uint32_t,size_t);
static inline uint32_t rd32(uint32_t a){
    uint32_t v;memcpy(&v,ssss_guest_ptr(a,4),4);return v;
}
static inline void wr32(uint32_t a,uint32_t v){
    memcpy(ssss_guest_ptr(a,4),&v,4);
}
