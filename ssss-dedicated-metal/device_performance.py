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
    # Do not change the native lifter or its pinned visual-audit source.
    # Device-only readbacks remain explicitly opt-in; real macOS CI keeps them.
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a='''#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(presents_%120==1)ssss_frame_health();
#else'''
    s=rep(s,a,'''#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(recomp_env("SSSS_DEVICE_GPU_AUDIT")&&presents_%120==1)ssss_frame_health();
#else''')
    p.write_text(s)
    # Same strict import classification, but avoid building a registry key
    # and searching a map on every already-explicit handler invocation.
    # All provider/authorization checks above this branch remain unchanged.
    p=H.parent/"ssss-host/integrate.py";s=p.read_text()
    a='''    auto it=registry().find(key_of(t.dll.c_str(),t.name.c_str()));
    return t.argc!=ARGC_UNKNOWN&&(t.ssss_explicit_handler||(it!=registry().end()&&it->second.fn==t.fn))?1:2;'''
    s=rep(s,a,'''    if(t.argc==ARGC_UNKNOWN)return 2;
    if(t.ssss_explicit_handler)return 1;
    auto it=registry().find(key_of(t.dll.c_str(),t.name.c_str()));
    return it!=registry().end()&&it->second.fn==t.fn?1:2;''')
    # The old lower_dll only case-folds the string, so a length mismatch
    # cannot equal this name. Preserve the original exact platform guard.
    a='if(lower_dll(t.dll.c_str())=="steam_api.dll"'
    s=rep(s,a,'if(t.dll.size()==sizeof("steam_api.dll")-1&&lower_dll(t.dll.c_str())=="steam_api.dll"')
    compile(s,str(p),"exec");p.write_text(s)
    print("SSSS_STRICT_IMPORT_CLASS_FAST_PATH_READY",flush=True)
    from dispatch_performance import kit as dispatch_kit
    dispatch_kit(k)
    print("SSSS_BIT_EXACT_REGISTER_FAST_PATH_READY",flush=True)
