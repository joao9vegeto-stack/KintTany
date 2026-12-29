#!/usr/bin/env python3
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("VC10 SEH overlay seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a="void ssss_set_se_translator(X86 *c) {"
    s=rep(s,a,(H/"seh.inc").read_text()+"\n"+a)
    a='        {"msvcr80.dll", "_except_handler4_common", ARGC_CDECL, pass},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","_except_handler3",ARGC_CDECL,ssss_except3},
        {"msvcr100.dll","_except_handler4_common",ARGC_CDECL,ssss_except4},''')
    p.write_text(s)
    p=k/"runtime/tests/msvc_eh_tests.cpp";s=p.read_text()
    a="static void nested(bool rethrow, bool fresh = false) {"
    s=rep(s,a,(H/"test.inc").read_text()+"\n"+a)
    a="    ssss_scope_and_identity_test();"
    s=rep(s,a,a+"\n    ssss_vc10_seh_test(false);\n    ssss_vc10_seh_test(true);")
    p.write_text(s)
    print("SSSS_VC10_SEH_APPLIED; scoped cleanup and filter evaluation; catch transfer not implemented",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path,required=True);main(p.parse_args().kit)
