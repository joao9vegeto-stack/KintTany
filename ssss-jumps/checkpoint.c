#include <stdlib.h>
#include "checkpoint.h"
struct SsssCheckpoint {
    jmp_buf env;
    struct SsssCheckpoint *parent;
    CPU *owner;
    uint32_t key, fs, esp, ebp, ebx, esi, edi;
    int value, armed;
};
static _Thread_local SsssCheckpoint *top;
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
    p->value=0; p->armed=1;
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
