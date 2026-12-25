"""Runtime graphics budget adaptation via the SDK's notification 300."""
import json,subprocess,tempfile,os
from pathlib import Path
HEADER="#ifndef PRAG_ADAPT_H\n#define PRAG_ADAPT_H\ntypedef struct { int slow,fast; unsigned long long last_change; } prag_adapt_state;\n/* One sample window of completed GPU work. Never change game timing. */\nstatic inline int prag_adapt_step(prag_adapt_state *s,int tier,double ms,double target,int hot,unsigned long long now) {\n    if(tier<0||tier>2||!(ms>0)||!(target>0))return tier;\n    if(hot || ms>target*0.90) {\n        s->fast=0;if(s->slow<3)++s->slow;\n        if(tier<2 && (hot || s->slow>=2) && now-s->last_change>=4000000000ull){\n            s->slow=s->fast=0;s->last_change=now;return tier+1;\n        }\n    } else if(ms<target*0.65) {\n        s->slow=0;if(s->fast<10)++s->fast;\n        if(tier>0 && s->fast>=8 && now-s->last_change>=20000000000ull){\n            s->slow=s->fast=0;s->last_change=now;return tier-1;\n        }\n    } else {s->slow=s->fast=0;}\n    return tier;\n}\nstatic inline double prag_gpu_p90(double *samples,unsigned valid) {\n    if(!valid || valid>30)return 0;\n    for(unsigned j=1;j<valid;j++){\n        double v=samples[j];unsigned k=j;\n        while(k && samples[k-1]>v){samples[k]=samples[k-1];--k;}\n        samples[k]=v;\n    }\n    return samples[(valid*9+9)/10-1];\n}\n#endif\n"
def apply(engine,once):
    p=engine/"dm/host/prag_adapt.h";p.write_text(HEADER)
    for path,a,b in json.loads(Path(__file__).with_name("perf62_hunks.json").read_text()):
        f=engine/path;f.write_text(once(f.read_text(),a,b))
    with tempfile.TemporaryDirectory() as d:
        t=Path(d); c=t/"test.c"
        c.write_text(r'''
#include "prag_adapt.h"
#include <assert.h>
int main(void) {
    double samples[30];
    for(int i=0;i<30;i++)samples[i]=i%8==0?45:20;
    assert(prag_gpu_p90(samples,30)==45);
    for(int i=0;i<30;i++)samples[i]=30-i;
    assert(prag_gpu_p90(samples,30)==27);
    assert(prag_gpu_p90(samples,0)==0);
    prag_adapt_state s={0,0,1000000000ull};
    assert(prag_adapt_step(&s,1,35,33.333,0,2000000000ull)==1);
    assert(prag_adapt_step(&s,1,35,33.333,0,5000000000ull)==2);
    for(int i=0;i<30;i++)assert(prag_adapt_step(&s,2,45,33.333,0,6000000000ull+i*1000000000ull)==2);
    for(int i=0;i<7;i++)assert(prag_adapt_step(&s,2,10,33.333,0,40000000000ull+i*1000000000ull)==2);
    assert(prag_adapt_step(&s,2,10,33.333,0,47000000000ull)==1);
    assert(prag_adapt_step(&s,1,10,33.333,1,48000000000ull)==1);
    assert(prag_adapt_step(&s,1,10,33.333,1,51000000000ull)==2);
    assert(prag_adapt_step(&s,2,0,33.333,0,52000000000ull)==2);
    for(int i=0;i<1000;i++){
       int tier=i%3; int q=prag_adapt_step(&s,tier,10+(i%50),16.667,i%7==0,60000000000ull+i*1000000000ull);
       assert(q>=0&&q<=2);
    }
    return 0;
}
''')
        e=dict(os.environ)
        for k in ("SDKROOT","IPHONEOS_DEPLOYMENT_TARGET","MACOSX_DEPLOYMENT_TARGET"):e.pop(k,None)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(p.parent),str(c),"-o",str(t/"test")],check=True,env=e)
        subprocess.run([str(t/"test")],check=True,env=e)
    print("[prag62] adaptive tier hysteresis/bounds/cooldown tests PASS",flush=True)
