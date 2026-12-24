"""Exact storage range tracking and optional MetalFX jitter convention."""
import json,os,platform,subprocess,sys,tempfile
from pathlib import Path
def apply(engine,once):
    p=engine/"dm/gfx/nvn/nvn_mtl.m"
    s=p.read_text()
    for a,b in json.loads(Path(__file__).with_name("perf55_hunks.json").read_text()):
        s=once(s,a,b)
    p.write_text(s)
    a=s.index("static uint64_t g_gsbh_gen;")
    b=s.index("// A store's place in the storage",a)
    code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
static uint64_t g_cbgen;
static void *realloc_or_die(void *p,size_t n,const char *why){(void)why;void *q=realloc(p,n);assert(q);return q;}
'''+s[a:b]+r'''
int main(void){
    for(unsigned i=0;i<400;i++)gsb_hold((void*)(uintptr_t)(0x10000+32*i),16);
    assert(g_gsbh_n==400);
    for(unsigned i=0;i<400;i++){
        assert(gsb_held((void*)(uintptr_t)(0x10000+32*i),16));
        assert(!gsb_held((void*)(uintptr_t)(0x10010+32*i),16));
    }
    gsb_hold((void*)(uintptr_t)0x10010,16);
    assert(g_gsbh_n==399);
    assert(gsb_held((void*)(uintptr_t)0x10000,48));
    g_cbgen++;
    assert(!gsb_held((void*)(uintptr_t)0x10000,48));
    uint32_t r=17;
    for(int trial=0;trial<512;trial++){
        unsigned char oracle[256]={0};g_cbgen++;
        for(int i=0;i<64;i++){r=r*1664525u+1013904223u;unsigned lo=(r>>16)%256;
            r=r*1664525u+1013904223u;unsigned n=1+(r>>16)%(256-lo);
            memset(oracle+lo,1,n);gsb_hold((void*)(uintptr_t)(0x10000+lo),n);}
        for(unsigned i=0;i<256;i++)assert(gsb_held((void*)(uintptr_t)(0x10000+i),1)==oracle[i]);
    }
    free(g_gsbh);puts("Storage range union / generation / 131072 bitmap checks PASS");
}
'''
    env=os.environ.copy()
    for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
    cc=["cc"]
    if sys.platform=="darwin":cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"test.c";p.write_text(code)
        subprocess.run(cc+["-std=c11","-O2",str(p),"-o",str(p.with_suffix(""))],env=env,check=True)
        subprocess.run([str(p.with_suffix(""))],env=env,check=True,timeout=30)
