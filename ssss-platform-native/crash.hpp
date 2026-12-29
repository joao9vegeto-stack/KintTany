#pragma once
#include <cstdint>
#include <cstddef>
#include <string>
namespace ssss::platform {
struct Crash {
    uint32_t code=0, build=0, address=0, flags=0, record_code=0, parameter_count=0;
    bool record_valid=false;
};
inline bool range32(uint32_t p,size_t n){
    return p>=0x10000u && n && n-1<=UINT32_MAX-p;
}
template<class Valid,class Read8>
std::string comment(uint32_t p,Valid valid,Read8 read8){
    std::string out;
    if(!p)return out;
    for(uint32_t i=0;i<512;++i){
        if(!range32(p,size_t(i)+1)||!valid(p+i,1)){out+="[invalid]";break;}
        uint8_t c=read8(p+i);
        if(!c)return out;
        out+=c>=32&&c<127?char(c):'?';
    }
    if(out.size()==512)out+="[truncated]";
    return out;
}
template<class Valid,class Read32>
Crash parse(uint32_t code,uint32_t pointers,uint32_t build,Valid valid,Read32 read32){
    Crash x{};x.code=code;x.build=build;
    if(!range32(pointers,8)||!valid(pointers,8))return x;
    uint32_t rec=read32(pointers);
    if(!range32(rec,20)||!valid(rec,20))return x;
    uint32_t count=read32(rec+16);
    if(count>15||!range32(rec,20u+count*4u)||!valid(rec,20u+count*4u))return x;
    x.record_code=read32(rec);x.flags=read32(rec+4);x.address=read32(rec+12);
    x.parameter_count=count;x.record_valid=true;
    return x;
}
}
