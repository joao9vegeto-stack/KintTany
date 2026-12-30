#include "navigation-replay.h"
#include <cassert>
#include <cstring>
#include <cstdio>
using namespace ssss_navigation;
int main(){
    Replay r;uint32_t packet=0;uint16_t bits=0;
    unsigned press=0,release=0,commands=0,done=0,fail=0;
    auto send=[&](uint16_t b,uint8_t h){bits=b?0x1000:h?0x0008:0;return ++packet;};
    auto log=[&](const char*e,unsigned i,uint32_t p,uint16_t w){
        (void)i;(void)p;(void)w;
        if(!strcmp(e,"RECEIPT_PRESS"))++press;
        if(!strcmp(e,"RECEIPT_RELEASE"))++release;
        if(!strcmp(e,"COMMAND"))++commands;
        if(!strcmp(e,"DONE"))++done;
        if(!strcmp(e,"INPUT_UNREAD"))++fail;
    };
    r.begin(0);
    for(unsigned t=0;t<2400;++t)r.tick(t*.1,(uint64_t(packet)<<16)|bits,send,log);
    assert(commands==16&&press==16&&release==16&&done==1&&!fail);
    Replay wrong;wrong.begin(0);wrong.tick(8,0,send,log);
    wrong.tick(8.5,(uint64_t(packet-1)<<16)|bits,send,log);
    wrong.tick(9,(uint64_t(packet)<<16)|0x4000,send,log);
    wrong.tick(14,0,send,log);
    assert(fail==1&&press==16&&release==16&&done==1);
    std::puts("SSSS_NAVIGATION_REPLAY_TEST_OK: exact packet, button, release, timeout");
}
