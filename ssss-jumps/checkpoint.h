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
#ifdef SSSS_JUMP_TESTING
int ssss_checkpoint_test_transfer(CPU *cpu, uint32_t key, int value);
#endif
#endif
