"""Skip unchanged float register transfers while preserving D3D state semantics."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Device performance seam changed: "+a[:140])
    return s.replace(a,b,1)
def apply(k):
    shutil.copyfile(H/"register-bank.h",k/"dx/ssss_register_bank.h")
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s='#include "ssss_register_bank.h"\n'+s
    a='''static void write_registers(float (*table)[4], uint32_t limit, uint32_t start, uint32_t data,
                            uint32_t count) {
    for (uint32_t i = 0; i < count && start + i < limit && data; ++i)
        for (uint32_t k = 0; k < 4; ++k) {
            uint32_t bits = rd32(data + (i * 4 + k) * 4);
            memcpy(&table[start + i][k], &bits, 4);
        }
}'''
    b='''static bool write_registers(float (*table)[4], uint32_t limit, uint32_t start, uint32_t data,
                            uint32_t count) {
    if(!data||start>=limit||!count)return false;
    const uint32_t n=std::min(count,limit-start);
    const uint32_t bytes=n*16u;
    if(data>=0x10000u&&gm_valid(data,bytes)){
        return ssss_register_bank::update(table+start,gm_ptr(data),bytes);
    }
    // Preserve the original per-word memory access behavior for unusual
    // guest ranges; do not read invalid guest memory via a bulk pointer.
    bool changed=false;
    for(uint32_t i=0;i<n;++i)for(uint32_t k=0;k<4;++k){
        uint32_t bits=rd32(data+(i*4+k)*4),old;
        memcpy(&old,&table[start+i][k],4);
        if(old!=bits){memcpy(&table[start+i][k],&bits,4);changed=true;}
    }
    return changed;
}'''
    s=rep(s,a,b)
    for which,limit in (("v",256),("p",224)):
        a=f"        write_registers(pl.{which}const, {limit}, arg(c, 1), arg(c, 2), arg(c, 3));\n        pl.{which}const_serial = d9_const_serial();"
        b=f"        if(write_registers(pl.{which}const, {limit}, arg(c, 1), arg(c, 2), arg(c, 3)))\n            pl.{which}const_serial = d9_const_serial();"
        s=rep(s,a,b)
    p.write_text(s)
    print("SSSS_BIT_EXACT_REGISTER_FAST_PATH_READY",flush=True)
