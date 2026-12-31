#pragma once
#include <stddef.h>
#include <stdint.h>
/* The registry is immutable for the life of the binary. Cache only exact
 * hits, as indices plus one. A miss retains the original lower-bound
 * semantics; never accept an address solely on the hash or guess a target.
 * One table per thread avoids atomics, races and shared cache thrashing. */
#define SSSS_DISPATCH_SLOTS 16384u
static inline size_t ssss_dispatch_lookup(const Entry *entries,size_t count,
                                         uint32_t address,uint32_t *slots){
    const uint32_t hash=address*UINT32_C(0x9e3779b1);
    const uint32_t slot=(hash^(hash>>16))&(SSSS_DISPATCH_SLOTS-1u);
    const uint32_t cached=slots[slot];
    if(cached&&(size_t)(cached-1u)<count&&entries[cached-1u].a==address)
        return (size_t)(cached-1u);
    size_t lo=0,hi=count;
    while(lo<hi){const size_t mid=lo+(hi-lo)/2;if(entries[mid].a<address)lo=mid+1;else hi=mid;}
    if(lo<count&&entries[lo].a==address&&lo<UINT32_MAX)slots[slot]=(uint32_t)lo+1u;
    return lo;
}
