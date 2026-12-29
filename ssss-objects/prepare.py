#!/usr/bin/env python3
"""Apply object lifetime additions on top of the exact approved host."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("VC10 object seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/crt_cpp.cpp";s=p.read_text()
    a="} // namespace\nvoid register_cpp() {"
    s=rep(s,a,(H/"objects.inc").read_text()+"\n"+a+"\n    ssss_register_object_family();")
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    print("SSSS_OBJECTS_APPLIED: classic locale and C++ stream construction/destruction, guest vtables, wide ctype",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
