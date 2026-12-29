#pragma once
#include <cstdint>
#include <cstddef>
#include <cstring>
#define GUEST_SIZE 0x20000u
extern uint8_t*g_mem;
enum {R_EAX,R_ECX,R_EDX,R_EBX,R_ESP,R_EBP,R_ESI,R_EDI};
struct X86 {
    uint32_t r[8],eip,eflags_cf,eflags_zf,eflags_sf,eflags_of,eflags_pf,eflags_af,eflags_misc,fs_base,fpu_top;
    uint16_t fpu_cw,fpu_sw,fpu_tag;
    uint32_t mxcsr_xor;
    double st[8];uint64_t st_bits[8];uint8_t st_exact[8];uint32_t xmm[8][4];
};
inline bool gm_valid(uint32_t a,uint32_t n){return a<GUEST_SIZE&&n<=GUEST_SIZE-a;}
inline uint32_t rd32(uint32_t a){uint32_t v;std::memcpy(&v,g_mem+a,4);return v;}
inline void wr32(uint32_t a,uint32_t v){std::memcpy(g_mem+a,&v,4);}
