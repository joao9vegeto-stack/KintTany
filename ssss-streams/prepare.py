#!/usr/bin/env python3
"""Independent laboratory, not included in a device IPA until validated."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned stream seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/crt_cpp.cpp";s=p.read_text()
    s=rep(s,"} // namespace\nvoid register_cpp() {",(HERE/"stream.inc").read_text()+"\n} // namespace\nvoid register_cpp() {\n    ssss_register_stream_lab();")
    p.write_text(s)
    p=HERE.parent/"ssss-host/audit.cpp";s=p.read_text()
    s=rep(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    p.write_text(s)
    print("SSSS_STREAM_ABI_LAB: 52 explicit char/wchar buffer and ios_base methods; constructors, RTTI and complete locale facets pending",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
