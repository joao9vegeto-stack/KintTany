#include <assert.h>
#include "rogue_clock_poll.h"
int main(void) {
    rogue_poll_state s={0};
    for(unsigned i=0;i<255;i++) assert(!rogue_poll_step(&s,1,2,1000000+i*1000));
    assert(rogue_poll_step(&s,1,2,1255000));
    rogue_poll_resume(&s,1315000);
    assert(rogue_poll_step(&s,1,2,1316000));
    assert(!rogue_poll_step(&s,1,3,1317000));
    assert(!rogue_poll_step(&s,2,3,1318000));
    assert(!rogue_poll_step(&s,2,3,1400000));
    assert(!rogue_poll_step(&s,2,3,1000));
    s=(rogue_poll_state){0};
    for(unsigned i=0;i<1000;i++) assert(!rogue_poll_step(&s,1,i,1000000+i*1000));
    return 0;
}
