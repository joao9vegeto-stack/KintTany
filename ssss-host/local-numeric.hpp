#pragma once
#include <algorithm>
#include <cstdint>
#include <stdexcept>
#include <string>
namespace ssss::num {
// Classic C locale formatting, Windows VC10 flags. Non-classic num_put
// facets are not implemented by this formatter.
inline std::u16string integer(uint32_t raw,bool signed_value,uint32_t flags,
                              uint64_t width,uint16_t fill){
    if(width>65536)throw std::length_error("stream width");
    unsigned radix=(flags&0xe00)==0x800?16:(flags&0xe00)==0x400?8:10;
    const char* digits=flags&4?"0123456789ABCDEF":"0123456789abcdef";
    bool neg=radix==10&&signed_value&&(raw&0x80000000u);
    uint32_t value=neg?0u-raw:raw;
    std::u16string number,prefix;
    do{number.push_back(char16_t(digits[value%radix]));value/=radix;}while(value);
    std::reverse(number.begin(),number.end());
    if(neg)prefix=u"-";
    else if(radix==10&&signed_value&&(flags&0x20))prefix=u"+";
    else if(raw&&(flags&8)){
        if(radix==16)prefix=(flags&4)?u"0X":u"0x";
        else if(radix==8)prefix=u"0";
    }
    size_t pad=width>prefix.size()+number.size()?size_t(width)-prefix.size()-number.size():0;
    std::u16string padding(pad,char16_t(fill));
    if((flags&0x1c0)==0x40)return prefix+number+padding;
    if((flags&0x1c0)==0x100)return prefix+padding+number;
    return padding+prefix+number;
}
}
