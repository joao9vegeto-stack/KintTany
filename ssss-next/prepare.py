#!/usr/bin/env python3
"""Apply experimental changes to the runner's checkout only; never alter the active IPA build."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
ROOT=HERE.parent
def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned anchor mismatch: "+a[:100])
    return s.replace(a,b,1)
def main(kit):
    imp=kit/"runtime/imports.cpp"
    s=imp.read_text()
    # These five exported VC10 globals are the same x86 scalar/pointer
    # storage used by the existing startup implementations, not copies.
    # Canonicalize only those names so __getmainargs sees the real IAT data.
    s=replace(s,'    std::string k = lower_dll(dll);\n    k += \'!\';','''    std::string k = lower_dll(dll);
    if(k=="msvcr100.dll" && name && (!strcmp(name,"_acmdln") || !strcmp(name,"_commode") ||
       !strcmp(name,"_fmode") || !strcmp(name,"__argc") || !strcmp(name,"__argv")))
        k="msvcr80.dll";
    k += '!';''')
    imp.write_text(s)
    # Existing integration appends compat.inc after the private registry.
    p=ROOT/"ssss-host/compat.inc"
    c=p.read_text()
    c+="\n"+(HERE/"compat-next.inc").read_text()
    p.write_text(c)
    i=ROOT/"ssss-host/integrate.py"
    s=i.read_text()
    s=replace(s,"void ssss_crt_compat_init(){ssss_register_crt_compat();}","void ssss_crt_compat_init(){ssss_register_crt_compat();ssss_register_next();}")
    s=replace(s,'if counts["registered"]<=154:raise RuntimeError("No registered-handler coverage improvement")','if counts["registered"]+counts["data"]<=221:raise RuntimeError("Second-stage coverage did not improve")')
    i.write_text(s)
    a=ROOT/"ssss-host/audit.cpp";s=a.read_text()
    s=replace(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"abi-next.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    a.write_text(s)
    print("SSSS_NEXT_COMPAT_APPLIED: exact VC10 scalar globals, C functions, Win32, BSTR, sockets and shader metadata",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
