#pragma once
#include <cstddef>
#include <cstring>
namespace ssss_register_bank {
// Both the guest and supported hosts use little-endian IEEE float words.
// Never compare float values: signed zero and NaN payloads must stay exact.
inline bool update(void*dst,const void*src,std::size_t bytes){
    if(!bytes||std::memcmp(dst,src,bytes)==0)return false;
    std::memcpy(dst,src,bytes);
    return true;
}
}
