#pragma once
#include <stdint.h>
#include <string.h>
// Original 004AD840 / 004ADA00. Two DWORDs per record. Compare the
// unsigned second DWORD only. Equal keys always come from the left.
static inline uint32_t ssss_key(const uint8_t* p){
    uint32_t k; memcpy(&k,p+4,4);return k;
}
static inline void ssss_merge(uint8_t* data,uint8_t* tmp,uint32_t split,uint32_t count){
    uint32_t i=0,j=split,k=0;
    while(i<split&&j<count){
        unsigned from=ssss_key(data+8*i)<=ssss_key(data+8*j)?i++:j++;
        memcpy(tmp+8*k++,data+8*from,8);
    }
    if(i<split)memcpy(tmp+8*k,data+8*i,8*(split-i));
    if(j<count)memcpy(tmp+8*k,data+8*j,8*(count-j));
    memcpy(data,tmp,8*count);
}
static inline void ssss_sort(uint8_t* data,uint8_t* tmp,uint32_t count){
    if(count<2)return;
    uint32_t split=(count+1)/2;
    ssss_sort(data,tmp,split);
    ssss_sort(data+8*split,tmp+8*split,count-split);
    ssss_merge(data,tmp,split,count);
}
#ifdef SSSS_PORT_SCHED_POLL
// Only the two direct cdecl calls from the sort owner. The caller
// overwrites the volatile registers and flags before reading them.
static int ssss_sort_call(CPU*c,uint32_t entry){
    uint32_t sp=c->esp,ret=rd32(sp);
    if(entry!=0x4ad840u||(ret!=0x4ad0e5u&&ret!=0x4ad0f2u))return 0;
    uint32_t a=rd32(sp+4),b=rd32(sp+8),lo=rd32(sp+12),hi=rd32(sp+16);
    if(lo>=hi||hi>=0x1000000u||hi-lo>=16384u||a<65536u||b<65536u)return 0;
    uint32_t n=hi-lo+1,len=n*8;
    uint64_t end=8ull*(hi+1);
    if(a+end>0x20000000ull||b+end>0x20000000ull||
        !((a+end<=b)||(b+end<=a)))return 0;
    uint8_t* d=(uint8_t*)ssss_guest_ptr(a+lo*8,len);
    uint8_t* t=(uint8_t*)ssss_guest_ptr(b+lo*8,len);
    ssss_sort(d,t,n);
    c->eax=a+lo*8;c->ecx=c->eax;c->edx=b+lo*8;
    c->eip=ret;c->esp=sp+4;
    static _Thread_local uint64_t calls,records;
    records+=n;
    if((++calls&4095u)==1u)
        fprintf(stderr,"SSSS_NATIVE_SORT calls=%llu records=%llu fs=%08x\n",
            (unsigned long long)calls,(unsigned long long)records,c->fs_base);
    return 1;
}
#endif
