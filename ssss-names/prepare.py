#!/usr/bin/env python3
import argparse,pathlib,shutil
H=pathlib.Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Type name seam: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    dest=k/"runtime/ssss-demangle"
    shutil.copytree(H/"vendor",dest,dirs_exist_ok=False)
    p=k/"runtime/CMakeLists.txt";s=p.read_text()
    s=rep(s,"set(POP_RUNTIME_SOURCES\n","set(POP_RUNTIME_SOURCES\n  ssss-demangle/lib/Demangle/MicrosoftDemangle.cpp\n  ssss-demangle/lib/Demangle/MicrosoftDemangleNodes.cpp\n")
    for t in ("recomp_runtime","recomp_runtime_testing"):
        a="target_include_directories("+t+" PUBLIC \${POP_ROOT} \${CMAKE_CURRENT_SOURCE_DIR})".replace("\\$","$")
        s=rep(s,a,a+"\ntarget_include_directories("+t+" PRIVATE \${CMAKE_CURRENT_SOURCE_DIR}/ssss-demangle/include)".replace("\\$","$"))
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    s=rep(s,"#include <vector>","#include <vector>\n#include <map>\n#include <mutex>\n#include <string>\n#include \"llvm/Demangle/Demangle.h\"")
    a="void typeinfo_destruct(X86 *c) {"
    s=rep(s,a,(H/"cache.inc").read_text()+"\n"+a+"\n    ssss_type_forget(c->r[R_ECX]);")
    a='        {"msvcr80.dll", "??1type_info@@UAE@XZ", 0, typeinfo_destruct},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","?_name_internal_method@type_info@@QBEPBDPAU__type_info_node@@@Z",1,ssss_type_name},
        {"msvcr100.dll","__clean_type_info_names_internal",ARGC_CDECL,ssss_type_cleanup},''')
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    print("SSSS_NAMES_APPLIED: pinned Microsoft demangler, cached guest type names and scoped cleanup",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
