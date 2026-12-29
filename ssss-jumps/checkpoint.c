#include <stdlib.h>
#include <limits.h>
#include <string.h>
#include "checkpoint.h"
struct SsssCheckpoint {
    jmp_buf env;
    struct SsssCheckpoint *parent;
    CPU *owner;
    uint32_t key, fs, esp, ebp, ebx, esi, edi;
    int value, armed;
    uint32_t guest_words[10];
    unsigned guest_abi, barrier_depth;
};
static _Thread_local SsssCheckpoint *top;
static _Thread_local unsigned barrier_depth;
static void require(int ok) { if (!ok) abort(); }
SsssCheckpoint *ssss_checkpoint_enter(CPU *cpu) {
    require(cpu != NULL);
    SsssCheckpoint *p=calloc(1,sizeof *p);
    require(p != NULL);
    p->parent=top; p->owner=cpu; top=p;
    return p;
}
jmp_buf *ssss_checkpoint_arm(SsssCheckpoint *p, CPU *cpu, uint32_t key) {
    require(p && p==top && p->owner==cpu && key);
    p->key=key; p->fs=cpu->fs_base; p->esp=cpu->esp; p->ebp=cpu->ebp;
    p->ebx=cpu->ebx; p->esi=cpu->esi; p->edi=cpu->edi;
    p->value=0; p->armed=1; p->guest_abi=0; p->barrier_depth=barrier_depth;
    return &p->env;
}
void ssss_checkpoint_resume(SsssCheckpoint *p, CPU *cpu) {
    require(p && p==top && p->owner==cpu && p->armed && p->value && p->fs==cpu->fs_base);
    cpu->esp=p->esp; cpu->ebp=p->ebp; cpu->ebx=p->ebx;
    cpu->esi=p->esi; cpu->edi=p->edi; cpu->eax=(uint32_t)p->value;
}
void ssss_checkpoint_leave(SsssCheckpoint *p) {
    require(p && p==top);
    top=p->parent;
    free(p);
}
/* x86 CRT jmp_buf prefix: six register/continuation words followed by
 * registration, try level, format cookie and unwind function. The six unused
 * unwind-data words are left untouched for this zero-vararg call form. */
static int seh_state(CPU *cpu,SsssRead32 rd,uint32_t *registration,uint32_t *level) {
    if(!cpu || !rd || cpu->fs_base<0x10000u)return 0;
    *registration=rd(cpu->fs_base);
    if(*registration==UINT32_MAX){*level=UINT32_MAX;return 1;}
    if(*registration<0x10000u || *registration>UINT32_MAX-15u)return 0;
    *level=rd(*registration+12u);
    return 1;
}
jmp_buf *ssss_checkpoint_arm_vc10(SsssCheckpoint *p,CPU *cpu,uint32_t key,
                                 uint32_t extra,uint32_t continuation,SsssRead32 rd,SsssWrite32 wr) {
    uint32_t reg=0,level=0;
    require(p && cpu && rd && wr && extra==0 && key>=0x10000u && key<=UINT32_MAX-63u);
    require(cpu->esp>=0x10004u && continuation && seh_state(cpu,rd,&reg,&level));
    jmp_buf *env=ssss_checkpoint_arm(p,cpu,key);
    uint32_t words[10]={cpu->ebp,cpu->ebx,cpu->edi,cpu->esi,cpu->esp-4u,
                        continuation,reg,level,0x56433230u,0};
    memcpy(p->guest_words,words,sizeof words);
    for(unsigned i=0;i<10;i++)wr(key+4u*i,words[i]);
    p->guest_abi=1;
    return env;
}
void ssss_checkpoint_barrier_enter(void) {
    require(barrier_depth<UINT_MAX); ++barrier_depth;
}
void ssss_checkpoint_barrier_leave(void) {
    require(barrier_depth>0); --barrier_depth;
}
int ssss_checkpoint_try_longjmp(CPU *cpu,uint32_t key,int value,SsssRead32 rd) {
    if(!cpu || !rd || !key)return 0;
    SsssCheckpoint *p=top;
    /* Stop at any native callback barrier or CPU/TEB boundary. An unarmed
     * nested frame is deliberately rejected rather than guessing its lifetime. */
    while(p && p->owner==cpu && p->armed && p->fs==cpu->fs_base &&
          p->barrier_depth==barrier_depth && p->key!=key)p=p->parent;
    if(!p || p->owner!=cpu || !p->armed || !p->guest_abi ||
       p->fs!=cpu->fs_base || p->barrier_depth!=barrier_depth || p->key!=key)return 0;
    uint32_t reg=0,level=0;
    if(!seh_state(cpu,rd,&reg,&level) || reg!=p->guest_words[6] ||
       level!=p->guest_words[7])return 0;
    for(unsigned i=0;i<10;i++)if(rd(key+4u*i)!=p->guest_words[i])return 0;
    while(top!=p)ssss_checkpoint_leave(top);
    p->value=value?value:1;
    longjmp(p->env,1);
}
#ifdef SSSS_JUMP_TESTING
/* Synthetic C-only transfer. Never link this into the game or call across
 * unknown callbacks, Windows SEH frames, locks or native C++ destructors. */
int ssss_checkpoint_test_transfer(CPU *cpu, uint32_t key, int value) {
    SsssCheckpoint *p=top;
    while (p && p->owner==cpu && p->armed && p->fs==cpu->fs_base && p->key!=key)
        p=p->parent;
    if (!p || p->owner!=cpu || !p->armed || p->fs!=cpu->fs_base || p->key!=key)
        return 0;
    while(top!=p) ssss_checkpoint_leave(top);
    p->value=value?value:1;
    longjmp(p->env,1);
}
#endif
