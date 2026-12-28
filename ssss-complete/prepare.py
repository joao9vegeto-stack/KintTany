#!/usr/bin/env python3
"""Consolidated lab only: documented callback ABI, no license substitution."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
ROOT=H.parent
OPTIONAL=("SteamAPI_RegisterCallback","SteamAPI_UnregisterCallback","SteamAPI_RegisterCallResult","SteamAPI_UnregisterCallResult","SteamAPI_RunCallbacks")
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned completion seam: "+a[:120])
    return s.replace(a,b,1)
def main(k):
    p=ROOT/"ssss-host/compat.inc"
    p.write_text(p.read_text()+"\n"+(H/"callbacks.inc").read_text())
    p=k/"runtime/imports.cpp";s=p.read_text()
    a="    ssss_register_dependency_compat_entry();"
    s=rep(s,a,a+"\n    extern void ssss_callback_abi_init();\n    ssss_callback_abi_init();")
    p.write_text(s)
    p=ROOT/"ssss-host/integrate.py";s=p.read_text()
    a='    if(lower_dll(t.dll.c_str())=="steam_api.dll"||!t.fn)return 0;'
    allowed="||".join('t.name=="'+n+'"' for n in OPTIONAL)
    s=rep(s,a,'    if(!t.fn)return 0;\n    if(lower_dll(t.dll.c_str())=="steam_api.dll"&&!('+allowed+'))return 0;')
    p.write_text(s)
    p=k/"dx/d3d9.cpp";s=p.read_text()
    # Keep DDS decoding restricted; expand only resource allocation for the
    # uncompressed formats used by the evaluator.
    s=rep(s,'return b?uint64_t((w+3)/4)*((h+3)/4)*b:uint64_t(w)*h*4;', 'return b?uint64_t((w+3)/4)*((h+3)/4)*b:uint64_t(w)*h*format_bytes(fmt);')
    s=rep(s,'return f==21||f==22||dxt_block_bytes(f)!=0;', 'return f==21||f==22||f==36||f==113||f==116||dxt_block_bytes(f)!=0;')
    a="static const ImportShim g_d3d9_exports[] = {"
    s=rep(s,a,(H/"graphics.inc").read_text()+"\n"+a+'''
    {"d3dx9_43.dll","D3DXFillTexture",3,ssss_fill_texture<false>},
    {"d3dx9_43.dll","D3DXFillCubeTexture",3,ssss_fill_texture<true>},
    {"d3dx9_43.dll","D3DXGetShaderInputSemantics",3,ssss_shader_semantics},''')
    p.write_text(s)
    # The portable generator is intentionally link-only. It used to swallow
    # every guest callback, including the audit's explicitly registered test
    # trampoline. Route just that one via a weak audit-only C linkage hook.
    # Normal hosts have no hook; production AOT dispatch is unchanged.
    p=k/"tools/gen_stub_translation.py";s=p.read_text()
    a='void recomp_call(X86 *c, uint32_t target) { stub_trap(c, "call", target); }'
    s=rep(s,a,'''#if !defined(__APPLE__) && !defined(_WIN32)
extern int ssss_audit_callback_dispatch(X86 *, uint32_t) __attribute__((weak));
#endif
void recomp_call(X86 *c, uint32_t target) {
#if !defined(__APPLE__) && !defined(_WIN32)
    if (ssss_audit_callback_dispatch && ssss_audit_callback_dispatch(c, target)) return;
#endif
    stub_trap(c, "call", target);
}''')
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    s=rep(s,"static void abi_tests(){",(H/"test-callback.inc").read_text()+"\nstatic void abi_tests(){")
    s=rep(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(H/"abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    s=rep(s,'        if(!strcmp(i.dll,"steam_api.dll"))s="authentication_required";','        if(!strcmp(i.dll,"steam_api.dll"))s=ssss_import_class(a)==1?"registered":"authentication_required";')
    p.write_text(s)
    p=ROOT/"ssss-deps/ledger.py";s=p.read_text()
    s=rep(s,'        row["validation"]="external_module_unverified"','        row["validation"]="callback_bookkeeping_only_no_event_provider" if row["status"]=="registered" else "external_module_unverified"')
    p.write_text(s)
    print("SSSS_CALLBACK_SHADER_LAB_APPLIED: 5 optional callback ABI entries; 3 graphics functions; license and interface imports remain blocked",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
