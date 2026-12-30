#pragma once
#include <cstdint>
namespace ssss_navigation {
// XInput wire masks differ from controls::PadBit and PadHat.
// Input is not acknowledged until the real GetState writes the exact packet
// and wire buttons into guest memory. Both press and release must be read.
struct Action{uint16_t buttons;uint8_t hat;uint16_t wire;};
inline constexpr Action actions[]={
    {1,0,0x1000}, // title: A (cross)
    {0,2,0x0008}, // one right: Battle, as observed in the device recording
    {1,0,0x1000}, // enter Battle
    {1,0,0x1000}, // VS
    {1,0,0x1000}, // player vs CPU
    {1,0,0x1000}, // rules
    {1,0,0x1000}, // player character
    {1,0,0x1000}, // player costume/confirmation
    {1,0,0x1000}, // CPU character
    {1,0,0x1000}, // CPU costume/confirmation
    {1,0,0x1000}, // arena/confirm
    // Build 27's final command occurred before the character grid
    // finished loading. Continue actual confirm presses after it appears.
    {1,0,0x1000},
    {1,0,0x1000},
    {1,0,0x1000},
    {1,0,0x1000},
    {1,0,0x1000}
};
class Replay{
    enum Phase{Initial,Gap,Press,Release,Done,Failed};
    Phase phase=Initial;
    double due=0,expires=0,pressed_at=0;
    uint32_t packet=0;
    unsigned index=0;
    static bool received(uint64_t value,uint32_t pkt,uint16_t wire){
        return (value>>16)==pkt&&uint16_t(value)==wire;
    }
public:
    bool started()const{return phase!=Initial;}
    void begin(double now){if(phase==Initial){phase=Gap;due=now+8;}}
    template<class Send,class Log> void tick(double now,uint64_t receipt,Send send,Log log){
        if(phase==Initial||phase==Done||phase==Failed)return;
        if(phase==Gap&&now>=due){
            const auto&a=actions[index];
            packet=send(a.buttons,a.hat);pressed_at=now;expires=now+6;phase=Press;
            log("COMMAND",index,packet,a.wire);
            return;
        }
        if(phase==Press){
            if(received(receipt,packet,actions[index].wire)&&now-pressed_at>=0.65){
                log("RECEIPT_PRESS",index,packet,actions[index].wire);
                packet=send(0,0);expires=now+6;phase=Release;return;
            }
            if(now>=expires){log("INPUT_UNREAD",index,packet,actions[index].wire);send(0,0);phase=Failed;}
        }else if(phase==Release){
            if(received(receipt,packet,0)){
                log("RECEIPT_RELEASE",index,packet,0);
                // Preserve the expected parser marker only after real input.
                log("STEP_ACK",index,packet,0);
                ++index;
                if(index==sizeof(actions)/sizeof(actions[0])){
                    log("DONE",index-1,packet,0);phase=Done;return;
                }
                phase=Gap;due=now+(index>=6?10.0:5.5);return;
            }
            if(now>=expires){log("INPUT_UNREAD",index,packet,0);phase=Failed;}
        }
    }
};
}
