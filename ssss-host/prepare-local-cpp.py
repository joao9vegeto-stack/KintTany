#!/usr/bin/env python3
import argparse,pathlib,shutil
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Local C++ seam: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    shutil.copyfile(H/"local-numeric.hpp",k/"runtime/ssss_local_numeric.hpp")
    p=k/"runtime/crt_cpp.cpp";s=p.read_text()
    s='#include "ssss_local_numeric.hpp"\n'+s
    # The allocation hook must be defined before the existing new_ template;
    # numeric output depends on the stream and family patches applied later.
    extra=(H/"local-cpp.inc").read_text()
    a="template<bool Signed> static void ssss_wide_integer(X86*c){"
    split=extra.index(a)
    s=rep(s,"template <bool Nothrow = false> void new_(X86 *c) {",extra[:split]+"\ntemplate <bool Nothrow = false> void new_(X86 *c) {")
    s=rep(s,"    const uint32_t p = heap_alloc(std::max(arg(c, 0), 1u), false);","    const uint32_t p = ssss_allocate_with_handler(c,std::max(arg(c,0),1u));")
    a="} // namespace\nvoid register_cpp() {"
    s=rep(s,a,extra[split:]+"\n"+a+"\n    ssss_register_local_cpp();")
    p.write_text(s)
    p=k/"runtime/misc.cpp";s=p.read_text()
    a="const ImportShim g_misc_shims[] = {"
    s=rep(s,a,(H/"local-ip.inc").read_text()+"\n"+a+'\n    {"iphlpapi.dll","GetIpAddrTable",3,ssss_ip_table},')
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a="void typeinfo_vtable(uint32_t table) {"
    s=rep(s,a,(H/"local-terminate.inc").read_text()+"\n"+a)
    a='        {"msvcr80.dll", "??1type_info@@UAE@XZ", 0, typeinfo_destruct},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","?terminate@@YAXXZ",ARGC_CDECL,ssss_terminate},
        {"msvcr100.dll","?set_terminate@@YAP6AXXZP6AXXZ@Z",ARGC_CDECL,ssss_set_terminate},''')
    p.write_text(s)
    p=H/"audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"local-cpp-abi.inc").read_text()+"\n"+a))
    print("SSSS_LOCAL_CPP_APPLIED: guest new-handler, classic wide integer output, offline IP table, explicit terminate",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=pathlib.Path);main(p.parse_args().kit)
