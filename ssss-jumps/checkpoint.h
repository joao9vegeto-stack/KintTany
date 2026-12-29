#ifndef SSSS_CHECKPOINT_H
#define SSSS_CHECKPOINT_H
#include <setjmp.h>
#include <stdint.h>
#include "cpu.h"
/* Candidate ABI: the owning generated C frame must remain alive.
 * No Windows SEH, callback or C++ unwind integration yet. */
typedef struct SsssCheckpoint SsssCheckpoint;
SsssCheckpoint *ssss_checkpoint_enter(CPU *cpu);
jmp_buf *ssss_checkpoint_arm(SsssCheckpoint *scope, CPU *cpu, uint32_t key);
void ssss_checkpoint_resume(SsssCheckpoint *scope, CPU *cpu);
void ssss_checkpoint_leave(SsssCheckpoint *scope);
/* Guest memory is supplied by the current CPU adapter. No raw host address
 * may be interpreted as a guest pointer. Only zero-vararg _setjmp3 supported. */
typedef uint32_t (*SsssRead32)(uint32_t);
typedef void (*SsssWrite32)(uint32_t,uint32_t);
jmp_buf *ssss_checkpoint_arm_vc10(SsssCheckpoint*,CPU*,uint32_t,uint32_t,uint32_t,SsssRead32,SsssWrite32);
int ssss_checkpoint_try_longjmp(CPU*,uint32_t,int,SsssRead32);
void ssss_checkpoint_barrier_enter(void);
void ssss_checkpoint_barrier_leave(void);
#ifdef SSSS_JUMP_TESTING
int ssss_checkpoint_test_transfer(CPU *cpu, uint32_t key, int value);
#endif
#endif
