#ifndef SSSS_CPU_QUERY_H
#define SSSS_CPU_QUERY_H
#include <stdint.h>
#include <time.h>
#include <stdlib.h>
/* Guest virtual CPU, not the physical ARM CPU. No unverified SIMD, AVX,
 * OSXSAVE or privileged capability is advertised. Unknown leaves zero. */
static inline void ssss_cpuid(CPU *c){
    uint32_t leaf=c->eax;
    c->eax=c->ebx=c->ecx=c->edx=0;
    if(leaf==0){
        c->eax=1;
        /* "RecompCPU   ", in x86 vendor order EBX, EDX, ECX. */
        c->ebx=0x6f636552u;c->edx=0x5043706du;c->ecx=0x20202055u;
    }else if(leaf==0x80000000u){
        c->eax=0x80000000u;
    }
    /* CPUID does not change EFLAGS. */
}
static inline void ssss_rdtsc(CPU *c){
    struct timespec t;
    if(clock_gettime(CLOCK_MONOTONIC,&t)!=0)abort();
    uint64_t n=(uint64_t)t.tv_sec*UINT64_C(1000000000)+(uint64_t)t.tv_nsec;
    c->eax=(uint32_t)n;c->edx=(uint32_t)(n>>32);
}
static inline void ssss_pushad(CPU *c){
    uint32_t sp=c->esp;
    push32(c,c->eax);push32(c,c->ecx);push32(c,c->edx);push32(c,c->ebx);
    push32(c,sp);push32(c,c->ebp);push32(c,c->esi);push32(c,c->edi);
}
static inline void ssss_popad(CPU *c){
    c->edi=pop32(c);c->esi=pop32(c);c->ebp=pop32(c);c->esp+=4;
    c->ebx=pop32(c);c->edx=pop32(c);c->ecx=pop32(c);c->eax=pop32(c);
}
#endif
