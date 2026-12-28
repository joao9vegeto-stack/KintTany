#!/usr/bin/env python3
"""VC10 STL container ABI, exact exports only; no guessed iostream layout."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned STL seam changed: "+a[:120])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/crt_cpp.cpp";s=p.read_text()
    s=replace(s,"#include <string>","#include <string>\n#include <vector>")
    s=replace(s,"} // namespace\nvoid register_cpp() {",(HERE/"stl10.inc").read_text()+"\n} // namespace\nvoid register_cpp() {\n    ssss_register_stl10();")
    p.write_text(s)
    p=HERE/"audit.cpp";s=p.read_text()
    s=replace(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"stl10-abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    p.write_text(s)
    print("SSSS_STL10_APPLIED: release container ABI, tracked iterators, recursive guest locks, stream offset data",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
