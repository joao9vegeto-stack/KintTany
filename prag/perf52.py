"""Selective 4ceb4384 CPU backports and optional presentation-only AA."""
import json, os, platform, subprocess, tempfile, sys
from pathlib import Path
def apply(engine,once):
    items=json.loads(Path(__file__).with_name("perf52_hunks.json").read_text())
    for path,a,b in items:
        p=engine/path
        p.write_text(once(p.read_text(),a,b))
    oldfmt,newfmt=items[1][1:]
    oracle=oldfmt.replace("fmt_of(","old_fmt_of(",1)
    header=(engine/"dm/gfx/nvn/nvn_hmap.h").read_text()
    code=header+"\n"+r'''
#include <assert.h>
#include <stdio.h>
#include <limits.h>
typedef struct { uint8_t bpb,bw,bh; } fmt_t;
'''+oracle+"\n"+newfmt+r'''
static void *ref_get(const nvn_hmap *m,const void *k) {
    if (!m->n) return NULL;
    for (uint32_t i=(uint32_t)nvn_hm_hash(k,m->klen)&(m->cap-1);;i=(i+1)&(m->cap-1)){
        if(!m->vals[i])return NULL;
        if(!memcmp(m->keys+(size_t)i*m->klen,k,m->klen))return m->vals[i];
    }
}
int main(void){
    for(int f=-512;f<=512;f++){fmt_t a=old_fmt_of(f),b=fmt_of(f);assert(a.bpb==b.bpb&&a.bw==b.bw&&a.bh==b.bh);}
    for(int sz=16;sz<=24;sz+=8){
        nvn_hmap m;nvn_hm_init(&m,sz);
        unsigned char k[1024][24];int values[1024];
        for(unsigned i=0;i<1024;i++){for(int j=0;j<sz;j++)k[i][j]=(i>>(8*(j%2)))^(j*17);values[i]=i;nvn_hm_put(&m,k[i],&values[i]);}
        for(unsigned i=0;i<1024;i++){assert(nvn_hm_get(&m,k[i])==ref_get(&m,k[i]));assert(nvn_hm_get(&m,k[i])==&values[i]);}
        for(unsigned i=0;i<1024;i+=3)assert(nvn_hm_del(&m,k[i])==&values[i]);
        for(unsigned i=0;i<1024;i++)assert(nvn_hm_get(&m,k[i])==ref_get(&m,k[i]));
        free(m.keys);free(m.vals);
    }
    puts("Texture format LUT and 16/24-byte hash lookup equivalence PASS");
}
'''
    env=os.environ.copy()
    for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"test.c";p.write_text(code)
        cc=["cc"]
        if sys.platform=="darwin":cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
        subprocess.run(cc+["-O2","-std=gnu11",str(p),"-o",str(p.with_suffix(""))],env=env,check=True)
        subprocess.run([str(p.with_suffix(""))],env=env,check=True,timeout=60)
    print("[prag-perf52] host LUT/hash tests passed; optional AA compiled in host present shader",flush=True)
