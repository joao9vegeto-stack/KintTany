"""Apply real presentation dimensions and log the native game scale negotiation."""
import json,subprocess,tempfile,os
from pathlib import Path
HEADER="/* Exact output canvas tiers; independent of guest render dimensions. */\n#ifndef PRAG_PRESENT_SIZE_H\n#define PRAG_PRESENT_SIZE_H\n#include <string.h>\nstatic inline int prag_present_size(const char *s,int *w,int *h) {\n    static const struct {const char *key;int w,h;} modes[]={\n        {\"480\",854,480},{\"720\",1280,720},{\"1080\",1920,1080},\n        {\"1440\",2560,1440},{\"2160\",3840,2160}\n    };\n    *w=*h=0;\n    if(!s)return 0;\n    for(unsigned i=0;i<sizeof modes/sizeof modes[0];++i)\n        if(!strcmp(s,modes[i].key)){*w=modes[i].w;*h=modes[i].h;return 1;}\n    return 0;\n}\n#endif\n"
def apply(engine,once):
    header=engine/"dm/ios/Sources/prag_present_size.h"
    header.write_text(HEADER)
    for path,a,b in json.loads(Path(__file__).with_name("perf60_hunks.json").read_text()):
        p=engine/path
        p.write_text(once(p.read_text(),a,b))
    # Test the exact C helper used by ObjC, with every tier and invalid input.
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        src=root/"test.c"
        src.write_text(r'''
#include "prag_present_size.h"
#include <assert.h>
int main(void) {
    int w,h;
    const char *keys[]={"480","720","1080","1440","2160"};
    int widths[]={854,1280,1920,2560,3840}, heights[]={480,720,1080,1440,2160};
    for(int i=0;i<5;i++) {
        assert(prag_present_size(keys[i],&w,&h)&&w==widths[i]&&h==heights[i]);
        assert(w>0&&h>0);
    }
    const char *bad[]={0,"","auto","4K","21600","-1","0","720p","999999999999999"};
    for(unsigned i=0;i<sizeof bad/sizeof bad[0];i++)assert(!prag_present_size(bad[i],&w,&h)&&!w&&!h);
    return 0;
}
''')
        e=dict(os.environ)
        for k in ("SDKROOT","IPHONEOS_DEPLOYMENT_TARGET","MACOSX_DEPLOYMENT_TARGET"):e.pop(k,None)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-I",str(header.parent),str(src),"-o",str(root/"test")],check=True,env=e)
        subprocess.run([str(root/"test")],check=True,env=e)
    print("[prag60] exact drawable tier C test PASS; guest scale telemetry installed",flush=True)
