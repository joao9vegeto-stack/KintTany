#ifndef ROGUE_CLOCK_POLL_H
#define ROGUE_CLOCK_POLL_H
#include <stdint.h>
typedef struct {
    uint64_t site, frame, start, last;
    unsigned count;
} rogue_poll_state;
/* Only long, dense runs of the same clock read in the same stack frame.
   Reset on progress, a different site, a scheduling gap or clock reversal. */
static inline int rogue_poll_step(rogue_poll_state *s, uint64_t site, uint64_t frame, uint64_t now) {
    if (!s->count || s->site != site || s->frame != frame || now < s->last ||
        now - s->last > 25000ull) {
        *s = (rogue_poll_state){site, frame, now, now, 1};
        return 0;
    }
    s->last = now;
    if (s->count < 256) ++s->count;
    return s->count >= 256 && now - s->start >= 200000ull;
}
static inline void rogue_poll_resume(rogue_poll_state *s, uint64_t now) {
    s->last = now;
}
#endif
