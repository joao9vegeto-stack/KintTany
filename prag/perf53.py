"""Thermal fallback for custom framegen and selective upstream fast guards."""
import json, os, platform, subprocess, sys, tempfile
from pathlib import Path
def apply(engine, once):
    items=json.loads(Path(__file__).with_name("perf53_hunks.json").read_text())
    for path,a,b in items:
        p=engine/path;p.write_text(once(p.read_text(),a,b))
    t=(engine/"dm/gfx/nvn/nvn_fg.inc").read_text()
    a=t.index("typedef struct { unsigned held, cool, warm; }")
    b=t.index("static int prag_fg_guard(void)",a)
    code="#include <assert.h>\n#include <stdio.h>\n"+t[a:b]+r'''
int main(void){
    prag_fg_guard_state s={0};
    assert(prag_fg_guard_step(&s,0,1)==0);
    for(int i=0;i<100;i++)assert(prag_fg_guard_step(&s,1,1)==1);
    for(int i=0;i<119;i++)assert(prag_fg_guard_step(&s,0,1)==1);
    assert(prag_fg_guard_step(&s,0,1)==2);
    assert(prag_fg_guard_step(&s,0,1)==0);
    assert(prag_fg_guard_step(&s,1,1)==1);
    for(int i=0;i<60;i++)assert(prag_fg_guard_step(&s,0,1)==1);
    assert(prag_fg_guard_step(&s,1,1)==1);
    for(int i=0;i<119;i++)assert(prag_fg_guard_step(&s,0,1)==1);
    assert(prag_fg_guard_step(&s,0,1)==2);
    assert(prag_fg_guard_step(&s,1,0)==0);
    assert(prag_fg_guard_step(&s,0,1)==0);
    puts("FrameGen thermal fallback and recovery state machine PASS");
}
'''
    env=os.environ.copy()
    for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
    cc=["cc"]
    if sys.platform=="darwin":cc=["xcrun","--sdk","macosx","clang","-target",platform.machine()+"-apple-macos14.0"]
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"guard.c";p.write_text(code)
        subprocess.run(cc+["-O2","-std=c11",str(p),"-o",str(p.with_suffix(""))],env=env,check=True)
        subprocess.run([str(p.with_suffix(""))],env=env,check=True,timeout=30)
