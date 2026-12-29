#!/usr/bin/env python3
"""Preserve host-only CRT FP controls across consecutive native imports.
No changes to the pinned CPU layout or AOT instruction semantics.
Apply after the bridge safety overlay.
"""
import sys
from pathlib import Path
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("FP bridge seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(p):
    s=p.read_text()
    a='extern "C" void ssss_host_import(Wire*w,uint32_t a){'
    s=rep(s,a,'''// The pinned AOT CPU has no x87 control word or MXCSR field.
    // Keep the host CRT's control values on the live owning X86 context.
    // Do not inherit state from a different TEB or cache it past thread exit.
static void ssss_fp_controls(X86&dst,const X86&src){
    dst.fpu_cw=src.fpu_cw;
    dst.mxcsr_xor=src.mxcsr_xor;
}
'''+a)
    a='    X86 c{};if(active)c=*active;else{c.eflags_misc=0x202;c.fpu_cw=0x37f;c.fpu_tag=0xffff;}'
    s=rep(s,a,'''    X86 c{};
    X86*owner=(active&&active->fs_base==w->fs)?active:nullptr;
    if(owner)c=*owner;else{c.eflags_misc=0x202;c.fpu_cw=0x37f;c.fpu_tag=0xffff;}''')
    a='    unpack(c,*w);X86*prev=active;active=&c;strict(&c,a);active=prev;pack(*w,c);'
    s=rep(s,a,'''    unpack(c,*w);X86*prev=active;active=&c;strict(&c,a);active=prev;
    if(owner&&owner->fs_base==c.fs_base)ssss_fp_controls(*owner,c);
    pack(*w,c);''')
    p.write_text(s)
    print("SSSS_FP_HOST_CONTROL_PERSISTENCE_APPLIED",flush=True)
if __name__=="__main__":main(Path(sys.argv[1]))
