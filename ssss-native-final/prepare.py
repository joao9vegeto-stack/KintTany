#!/usr/bin/env python3
"""Harden the two verified caller bodies without editing the source PE."""
from pathlib import Path
import re,sys,shutil
H=Path(__file__).resolve().parent
def main(p):
    text=p.read_text()
    pattern=r"ssss_checkpoint_arm_vc10\(scope,c,rd32\(c->esp\),rd32\(c->esp\+4\),(0x[0-9A-F]{8}u),rd32,wr32\)"
    text,n=re.subn(pattern,r"ssss_checked_arm(scope,c,\1)",text)
    if n!=2:raise RuntimeError("expected exactly two caller checkpoint replacements")
    anchor='#include "checkpoint.h"'
    if text.count(anchor)!=1:raise RuntimeError("candidate header mismatch")
    text=text.replace(anchor,anchor+'\n#include "checked.h"')
    shutil.copyfile(H/"checked.h",p.parent/"checked.h")
    p.write_text(text)
    print("SSSS_CHECKED_CALLERS_APPLIED 2",flush=True)
if __name__=="__main__":main(Path(sys.argv[1]))
