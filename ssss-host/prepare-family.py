#!/usr/bin/env python3
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Family seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/crt_cpp.cpp";s=p.read_text()
    s=rep(s,"#include <string>","#include <string>\n#include <mutex>")
    a="} // namespace\nvoid register_cpp() {"
    s=rep(s,a,(H/"family.inc").read_text()+"\n"+a+"\n    ssss_register_family();")
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a='        {"msvcr80.dll", "??1type_info@@UAE@XZ", 0, typeinfo_destruct},'
    s=rep(s,a,a+'\n        {"msvcr100.dll","?_type_info_dtor_internal_method@type_info@@QAEXXZ",0,typeinfo_destruct},')
    p.write_text(s)
    p=H/"audit.cpp";s=p.read_text()
    a="static void abi_tests(){"
    s=rep(s,a,'''static uint32_t ssss_family_sync_result=0;
static void ssss_family_test_sync(X86*c){set_eax(c,ssss_family_sync_result);}
'''+a)
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    s=rep(s,a,(H/"family-abi.inc").read_text()+"\n"+a)
    p.write_text(s)
    print("SSSS_FAMILY_APPLIED: VC10 char/wchar stream state, virtual flush, locale refcount and typeinfo cleanup",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
