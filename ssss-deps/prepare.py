#!/usr/bin/env python3
"""Independent complete-dependency audit; no device build or Steam emulation."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
HOST=H.parent/"ssss-host"
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned dependency seam: "+a[:120])
    return s.replace(a,b,1)
def main(k):
    # Append after next-stage code so ordinal aliases see all real handlers.
    p=HOST/"compat.inc";s=p.read_text()
    p.write_text(s+'\n#include "win32.h"\n#include "../platform/os.h"\n'+(H/"system.inc").read_text())
    p=k/"runtime/imports.cpp";s=p.read_text()
    a="    imports_register_baton_free(g_misc_free_shims, g_misc_free_shim_count);"
    s=rep(s,a,a+"\n    extern void ssss_register_dependency_compat_entry();\n    ssss_register_dependency_compat_entry();")
    p.write_text(s)
    p=HOST/"compat.inc";p.write_text(p.read_text()+"\nvoid ssss_register_dependency_compat_entry(){ssss_register_dependency_compat();}\n")
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    s=rep(s,"    uint32_t references = 1;","    uint32_t references = 1;\n    uint32_t ssss_handle_flags = 0;")
    s=rep(s,"void k_CloseHandle(X86 *c) {\n",'''void k_CloseHandle(X86 *c) {
    if(auto*o=handle_any(arg(c,0));o&&(o->ssss_handle_flags&2u)){
        set_last_error(6);set_eax(c,0);return;
    }
''')
    a="const ImportShim g_kernel32_shims[] = {"
    s=rep(s,a,(H/"kernel.inc").read_text()+"\n"+a+'\n    {"KERNEL32.dll","GetFileTime",4,ssss_get_file_time},\n    {"KERNEL32.dll","SetHandleInformation",3,ssss_set_handle_info},')
    p.write_text(s)
    p=k/"runtime/misc.cpp";s=p.read_text()
    s='#include <arpa/inet.h>\n#include <cstring>\n'+s
    a="void s_WSAGetLastError(X86 *c) {"
    s=rep(s,a,(H/"network.inc").read_text()+"\n"+a)
    a='    {"WS2_32.dll", "WSAGetLastError", 0, s_WSAGetLastError},'
    s=rep(s,a,a+'''
    {"WS2_32.dll","inet_pton",3,ssss_inet_pton},
    {"WS2_32.dll","inet_ntop",4,ssss_inet_ntop},
    {"WS2_32.dll","ord151",2,ssss_fd_isset},
    {"WS2_32.dll","__WSAFDIsSet",2,ssss_fd_isset},''')
    p.write_text(s)
    p=k/"runtime/kernel32_wide.cpp";s=p.read_text()
    a="void k_GetPrivateProfileStringW(X86 *c) {"
    s=rep(s,a,(H/"profile.inc").read_text()+"\n"+a)
    a="void k_WritePrivateProfileStringW(X86 *c) {"
    start=s.index(a);end=s.index("\nvoid ",start+len(a))
    body=s[start:end]
    body=rep(body,a,"template<bool Wide> void ssss_write_profile(X86 *c) {")
    for arg in [0,1,2,3]:
        expr=f"gm_wstr(arg(c, {arg}))"
        body=body.replace(expr,f"(Wide?gm_wstr(arg(c, {arg})):gm_str(arg(c, {arg})))")
    s=s[:start]+body+"\nvoid k_WritePrivateProfileStringW(X86*c){ssss_write_profile<true>(c);}\nvoid ssss_write_profile_a(X86*c){ssss_write_profile<false>(c);}\n"+s[end:]
    a='    {"KERNEL32.dll", "GetPrivateProfileStringW", 6, k_GetPrivateProfileStringW},'
    s=rep(s,a,a+'''
    {"KERNEL32.dll","GetPrivateProfileStringA",6,ssss_profile_string_a},
    {"KERNEL32.dll","GetPrivateProfileSectionNamesA",3,ssss_profile_sections_a},
    {"KERNEL32.dll","WritePrivateProfileStringA",4,ssss_write_profile_a},''')
    p.write_text(s)
    p=k/"runtime/user32_wide.cpp";s=p.read_text()
    a="void register_w(X86 *c) {"
    s=rep(s,a,'''void ssss_register_ex_w(X86*c){
    uint32_t p=arg(c,0);
    if(!p||!gm_valid(p,48)||rd32(p)!=48||rd32(p+12)>65536||rd32(p+16)>65536){set_eax(c,0);return;}
    register_class_named(c,true,4);
}
'''+a)
    a='    W("RegisterClassW", 1, register_w),'
    s=rep(s,a,a+'\n    W("RegisterClassExW", 1, ssss_register_ex_w),')
    a='    W("MapVirtualKeyW", 2, map_key),'
    s=rep(s,a,a+'\n    W("MapVirtualKeyExW", 3, map_key),')
    p.write_text(s)
    p=HOST/"audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+'\n'+a))
    print("SSSS_DEPENDENCY_COMPAT_APPLIED: ordinal bindings, path, file, INI, IP, window and VC10 object ABI",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
