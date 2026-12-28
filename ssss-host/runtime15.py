#!/usr/bin/env python3
"""Broad CRT10 compatibility pass; exact names, real guest-owned state."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned runtime15 seam: "+a[:100])
    return s.replace(a,b,1)
def add_entries(s,anchor,entries):
    return rep(s,anchor,anchor+"\n    const ImportShim ssss15[]={\n"+''.join(f'        {{"msvcr100.dll","{n}",ARGC_CDECL,{f}}},\n' for n,f in entries)+"    };\n    imports_register(ssss15,sizeof ssss15/sizeof ssss15[0]);")
def main(k):
    p=k/"runtime/crt_startup.cpp";s=p.read_text()
    s=rep(s,"void empty_(X86 *c) {",(HERE/"locale15.inc").read_text()+"\nvoid empty_(X86 *c) {")
    s=rep(s,"uint32_t ssss_vc10_matherr(){","bool ssss_locale_supported(uint32_t p){ssss_loc_reset();return !p||ssss_locales.count(p)!=0;}\nuint32_t ssss_vc10_matherr(){")
    s=add_entries(s,"    imports_register(vc10,sizeof vc10/sizeof vc10[0]);",[
       ("_create_locale","ssss_create_locale"),("_free_locale","ssss_free_locale"),("_get_current_locale","ssss_current_locale"),
       ("mbstowcs","ssss_mbstowcs"),("wcstombs","ssss_wcstombs"),
       ("_splitpath","ssss_splitpath<false>"),("_wsplitpath","ssss_splitpath<true>"),
       ("_makepath","ssss_makepath<false>"),("_wmakepath","ssss_makepath<true>"),("_wfullpath","ssss_wfullpath"),("ldiv","ssss_ldiv")])
    p.write_text(s)
    p=k/"runtime/crt_stdio.cpp";s=p.read_text()
    s=rep(s,"namespace crt {\nnamespace {","namespace crt {\nbool ssss_locale_supported(uint32_t);\nnamespace {")
    s=rep(s,"} // namespace\nvoid register_stdio() {",(HERE/"stdio15.inc").read_text()+"\n} // namespace\nvoid register_stdio() {")
    s=add_entries(s,"    imports_register(entries, sizeof entries / sizeof entries[0]);",[
       ("fopen_s","ssss_fopen_s"),("_vsprintf_l","ssss_locale_print<false,false>"),
       ("_vsnprintf_l","ssss_locale_print<false,true>"),("_vswprintf_c_l","ssss_locale_print<true,true>")])
    p.write_text(s)
    # Existing signed/unsigned integer and floating conversion handlers
    # already implement C/1252 number syntax; explicit locale objects are
    # validated before forwarding. Do not alias arbitrary C++ mangled names.
    p=k/"runtime/crt_strings.cpp";s=p.read_text()
    s=rep(s,"namespace crt {\nnamespace {","namespace crt {\nbool ssss_locale_supported(uint32_t);\nnamespace {")
    p.write_text(s)
    p=HERE/"compat.inc";s=p.read_text()
    s+='''
static void ssss_register_locale_numeric(){
    ssss_alias("msvcr100.dll","_strtoi64_l","msvcr80.dll","_strtoi64_l");
    ssss_alias("msvcr100.dll","_strtoui64_l","msvcr80.dll","_strtoui64_l");
    ssss_alias("msvcr100.dll","_strtod_l","msvcr80.dll","_strtod_l");
}
'''
    p.write_text(s)
    p=HERE/"integrate.py";s=p.read_text()
    s=rep(s,"void ssss_crt_compat_init(){ssss_register_crt_compat();ssss_register_next();}","void ssss_crt_compat_init(){ssss_register_crt_compat();ssss_register_next();ssss_register_locale_numeric();}")
    p.write_text(s)
    p=HERE/"audit.cpp";s=p.read_text()
    s=rep(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"runtime15-abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    p.write_text(s)
    print("SSSS_RUNTIME15_APPLIED: locale lifetime, multibyte, path manipulation, numeric locale and secure streams",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
