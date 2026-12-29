from pathlib import Path
import argparse
H=Path(__file__).resolve().parent;ROOT=H.parent
def main(k):
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a=s.index("static void ssss_dynamic_cast(X86*c){")
    b=s.index("// VC10 length_error/out_of_range",a)
    if "unsupported non-single-inheritance dynamic_cast" not in s[a:b]:
        raise RuntimeError("RTTI seam changed")
    s=s[:a]+(H/"cast.inc").read_text()+"\n"+s[b:]
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    if s.count(a)!=1:raise RuntimeError("RTTI audit seam changed")
    p.write_text(s.replace(a,(H/"abi.inc").read_text()+"\n"+a,1))
    print("SSSS_RTTI_MI_OVERLAY_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=Path);main(p.parse_args().kit)
