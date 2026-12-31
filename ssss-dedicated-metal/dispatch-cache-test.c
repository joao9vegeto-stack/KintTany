#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef struct{uint32_t a;void(*fn)(void);} Entry;
#include "dispatch-cache.h"
static Entry entries[192757];
static uint32_t cache[SSSS_DISPATCH_SLOTS];
static size_t oracle(uint32_t a){
    size_t l=0,h=sizeof entries/sizeof entries[0];while(l<h){size_t m=l+(h-l)/2;if(entries[m].a<a)l=m+1;else h=m;}return l;
}
int main(void){
    const size_t n=sizeof entries/sizeof entries[0];
    uint32_t a=0x400000u,x=0xAB83C19Fu;
    for(size_t i=0;i<n;++i){a+=1u+(uint32_t)(i%113u);entries[i].a=a;}
    for(size_t i=0;i<n;++i){assert(ssss_dispatch_lookup(entries,n,entries[i].a,cache)==i);}
    for(size_t i=0;i<1000000;++i){
        x=x*UINT32_C(1664525)+UINT32_C(1013904223);
        uint32_t key=(i&1u)?entries[x%n].a:entries[x%n].a+(x%13u);
        assert(ssss_dispatch_lookup(entries,n,key,cache)==oracle(key));
    }
    assert(ssss_dispatch_lookup(entries,n,0,cache)==0);
    assert(ssss_dispatch_lookup(entries,n,UINT32_MAX,cache)==n);
    puts("SSSS_DISPATCH_CACHE_EXACT_1192757_CASES_OK");
    return 0;
}
