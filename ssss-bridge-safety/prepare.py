#!/usr/bin/env python3
"""Harden the native host bridge without touching the pinned AOT objects."""
import sys
from pathlib import Path
def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError("bridge seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(p):
    s=p.read_text()
    a="static void strict(X86*c,uint32_t a){"
    s=replace(s,a,'''// The arena is flat; these checks are bounds, not Windows page permissions.
static bool ssss_bridge_span(uint32_t a,size_t n){
    return g_mem&&a>=0x10000u&&a<GUEST_SIZE&&n&&n<=GUEST_SIZE-a;
}
static void ssss_bridge_fault(const char*reason,uint32_t a,uint32_t sp){
    fprintf(stderr,"SSSS_BRIDGE_FAULT %s target=%08x esp=%08x\\n",reason,a,sp);
    fflush(stderr);abort();
}
static void strict(X86*c,uint32_t a){''')
    a="    if(!imports_dispatch(c,a)){"
    s=replace(s,a,'''    uint32_t sp=c->r[R_ESP];
    uint8_t argc=imports_argc(a);
    if(argc==ARGC_UNKNOWN)ssss_bridge_fault("unknown import ABI",a,sp);
    // Cdecl is variable-length. Only the return slot is known here; individual
    // handlers must validate their own arguments and pointed-to guest objects.
    size_t bytes=argc==ARGC_CDECL?4u:4u+4u*argc;
    if(!ssss_bridge_span(sp,bytes))ssss_bridge_fault("import stack outside arena",a,sp);
    uint32_t ret=rd32(sp);
#ifdef SSSS_STARTUP_SMOKE
    // The registry can grow during the shim. Don't keep its string pointer.
    char import_name[256]={};
    if(n)snprintf(import_name,sizeof import_name,"%s",n);
#endif
    if(!imports_dispatch(c,a)){''')
    a='fprintf(stderr,"IMPORT_DISPATCH_FAILED %s\\n",n?n:"unknown");'
    s=replace(s,a,'fprintf(stderr,"IMPORT_DISPATCH_FAILED target=%08x\\n",a);')
    a="#ifdef SSSS_STARTUP_SMOKE\n    // This is a diagnostic executable only;"
    s=replace(s,a,'''    // Every registered import returning normally must consume its declared
    // argument count, including the return slot, and resume the same caller.
    if(c->r[R_ESP]!=sp+bytes||c->eip!=ret)
        ssss_bridge_fault("import return ABI mismatch",a,c->r[R_ESP]);
#ifdef SSSS_STARTUP_SMOKE
    n=import_name[0]?import_name:nullptr;
    // This is a diagnostic executable only;''')
    a='uint32_t sp=c->r[R_ESP];if(sp<0x10000||!gm_valid(sp,4))'
    s=replace(s,a,'uint32_t sp=c->r[R_ESP];if(!ssss_bridge_span(sp,4))')
    a='if(c->r[R_ESP]<sp+4u){fputs("RETURN_ABI_NOT_READY\\n",stderr);abort();}c->eip=ret;'
    s=replace(s,a,'''if(c->r[R_ESP]<sp+4u||c->r[R_ESP]>GUEST_SIZE)
        ssss_bridge_fault("native return stack outside arena",a,c->r[R_ESP]);
    c->eip=ret;''')
    p.write_text(s)
    print("SSSS_BRIDGE_BOUNDS_APPLIED",flush=True)
if __name__=="__main__":main(Path(sys.argv[1]))
