#ifndef SSSS_CHECKED_VC10_H
#define SSSS_CHECKED_VC10_H
#include <stdio.h>
#include <stdlib.h>
#include "checkpoint.h"
extern int ssss_guest_range_valid(uint32_t,size_t);
enum SsssArmStatus { SSSS_ARM_OK, SSSS_ARM_STACK, SSSS_ARM_BUFFER, SSSS_ARM_TEB, SSSS_ARM_SEH, SSSS_ARM_VARARGS };
static inline int ssss_arm_range(uint32_t p,size_t n){
    return p>=0x10000u && n && n-1<=UINT32_MAX-p && ssss_guest_range_valid(p,n);
}
static inline enum SsssArmStatus ssss_arm_validate(CPU*c,uint32_t*key){
    if(!c||!key||c->esp<0x10004u||!ssss_arm_range(c->esp-4,12))return SSSS_ARM_STACK;
    uint32_t k=rd32(c->esp);
    if(!ssss_arm_range(k,64))return SSSS_ARM_BUFFER;
    if(rd32(c->esp+4)!=0)return SSSS_ARM_VARARGS;
    if(!ssss_arm_range(c->fs_base,4))return SSSS_ARM_TEB;
    uint32_t reg=rd32(c->fs_base);
    if(reg!=UINT32_MAX&&!ssss_arm_range(reg,16))return SSSS_ARM_SEH;
    *key=k;return SSSS_ARM_OK;
}
static inline jmp_buf *ssss_checked_arm(SsssCheckpoint *p,CPU*c,uint32_t continuation){
    uint32_t key=0;
    enum SsssArmStatus status=ssss_arm_validate(c,&key);
    if(status!=SSSS_ARM_OK){
        fprintf(stderr,"SSSS_VC10_CHECKPOINT_REJECTED status=%u continuation=%08x\n",(unsigned)status,continuation);
        fflush(stderr);abort();
    }
    return ssss_checkpoint_arm_vc10(p,c,key,0,continuation,rd32,wr32);
}
#endif
