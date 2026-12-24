"""Exact native helper regression. No game data or Metal calls."""
import json, os, platform, subprocess, tempfile, sys
from pathlib import Path

def apply(engine, once):
    p=engine/"dm/gfx/nvn/nvn_mtl.m"
    old,new=json.loads(Path(__file__).with_name("quality_neon.json").read_text())[0]
    s=p.read_text()
    for a,b in json.loads(Path(__file__).with_name("quality_neon.json").read_text()):
        s=once(s,a,b)
    p.write_text(s)
    oracle=old.replace("static void ix_minmax(","static void scalar_oracle(",1)
    code=r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#if defined(__aarch64__)
#include <arm_neon.h>
#endif
'''+oracle+"\n"+new+r'''
static uint32_t rng=123;
static uint32_t rnd(void){rng=rng*1664525u+1013904223u;return rng;}
int main(void){
    uint8_t a[1030];uint16_t b[1030];uint32_t c[1030];
    for(int t=0;t<128;t++){
        for(int j=0;j<1030;j++){a[j]=rnd();b[j]=rnd();c[j]=rnd();}
        a[t]=255;b[t]=65535;c[t]=UINT32_MAX;
        for(int size=1;size<=4;size*=2)for(int n=-1;n<=1025;n++){
            const void *p=size==1?(const void*)(a+1):size==2?(const void*)(b+1):(const void*)(c+1);
            uint32_t x,y,u,v;
            scalar_oracle(p,size,n,&x,&y);ix_minmax(p,size,n,&u,&v);
            assert(x==u && y==v);
        }
    }
#if defined(__aarch64__)
    puts("NEON vs scalar: 394368 cases PASS");
#else
    puts("Scalar fallback only; NEON needs ARM64 runtime");
#endif
}
'''
    env=os.environ.copy()
    for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):
        env.pop(k,None)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"test.c";p.write_text(code)
        cc=["cc"]
        if sys.platform=="darwin":cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
        sanitizer="-fsanitize-trap=undefined" if sys.platform=="darwin" else "-fno-sanitize-recover=all"
        subprocess.run(cc+["-O2","-std=c11","-fsanitize=undefined",sanitizer,str(p),"-o",str(p.with_suffix(""))],check=True,env=env)
        subprocess.run([str(p.with_suffix(""))],check=True,env=env,timeout=60)
