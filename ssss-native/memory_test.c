#include "cpu.h"
#include <assert.h>
#include <stdio.h>
int ssss_guest_init(size_t);
void ssss_guest_destroy(void);
int main(void) {
    assert(ssss_guest_init(16u*1024u*1024u)==0);
    wr32(4097,0x89abcdefu);
    assert(rd8(4097)==0xef && rd16(4098)==0xabcd && rd32(4097)==0x89abcdefu);
    wr64(5001,0x0123456789abcdefull);
    assert(rd64(5001)==0x0123456789abcdefull);
    CPU c={0}; c.esp=0x800000; c.fs_base=0x10000;
    push32(&c,0xaabbccddu);
    assert(c.esp==0x7ffffc && pop32(&c)==0xaabbccddu && c.esp==0x800000);
    FS_WR32(&c,4,0x34567890);
    assert(FS_RD32(&c,4)==0x34567890);
    wr32(0x20000,3); assert(atomic_xadd32(0x20000,4)==3 && rd32(0x20000)==7);
    XMM x={0}; x.u32[0]=0x7f800001u; x.u32[3]=0xffffffffu;
    wrxm(6003,x); XMM y=rdxm(6003); assert(y.u32[0]==x.u32[0] && y.u32[3]==x.u32[3]);
    wrf64(7003,3.25); assert(rdf64(7003)==3.25);
    ssss_guest_destroy();
    puts("GUEST_MEMORY_ARM64_OK"); return 0;
}
