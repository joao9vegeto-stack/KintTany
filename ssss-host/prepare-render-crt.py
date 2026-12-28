#!/usr/bin/env python3
"""Wire validated CTAB parser to D3D9, and secure C formatting/scanning."""
import argparse,pathlib,shutil
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Render/CRT seam: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"dx/com.h";s=p.read_text()
    s=rep(s,"    IF_COUNT\n};","    IF_SSSS_CTAB,\n    IF_COUNT\n};")
    s=rep(s,"    K_D3D9PS,\n};","    K_D3D9PS,\n    K_SSSS_CTAB,\n};");p.write_text(s)
    shutil.copyfile(H/"ctab.hpp",k/"dx/ssss_ctab.hpp")
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s='#include "ssss_ctab.hpp"\n'+s
    a="static const ImportShim g_d3d9_exports[] = {"
    s=rep(s,a,(H/"ctab-com.inc").read_text()+"\n"+a+'\n    {"d3dx9_43.dll","D3DXGetShaderConstantTableEx",3,ssss_get_ctab},')
    a='    com_define(IF_D3D9, "d3d9.dll", "IDirect3D9", g_d3d9, std::size(g_d3d9));'
    s=rep(s,a,"    ssss_ct_register();\n"+a);p.write_text(s)
    p=k/"runtime/crt_stdio.cpp";s=p.read_text()
    s=rep(s,"uint32_t scan(Input &in, uint32_t fmt, Args args, bool wide) {","uint32_t scan(Input &in, uint32_t fmt, Args args, bool wide, bool secure=false) {")
    # Scan into temporary storage so an oversized token never overwrites
    # either a short destination or its following guard bytes.
    a="            uint32_t n = 0;\n            while (n < width && !in.ended()) {"
    s=rep(s,a,'''            uint32_t capacity=secure&&!suppress?args.u32():0;
            std::vector<uint32_t> pending;
            if(secure&&!suppress&&(!capacity||!dest||capacity>bound||!gm_valid(dest,uint64_t(capacity)*(target_wide?2:1)))){
                in.finish();return assigned;
            }
            uint32_t n = 0;
            while (n < width && !in.ended()) {''')
    s=rep(s,"                if (!suppress)\n                    store(dest, n, ch, target_wide);","                if (!suppress){\n                    if(secure){if(n<capacity)pending.push_back(ch);}\n                    else store(dest,n,ch,target_wide);\n                }")
    s=rep(s,"            if (!suppress) {\n                if (!character)\n                    store(dest, n, 0, target_wide);",'''            if (!suppress) {
                if(secure){
                    if(uint64_t(n)+(character?0:1)>capacity){
                        if(!character)store(dest,0,0,target_wide);
                        break;
                    }
                    for(unsigned k=0;k<pending.size();++k)store(dest,k,pending[k],target_wide);
                }
                if (!character)
                    store(dest, n, 0, target_wide);''')
    a="} // namespace\nvoid register_stdio() {"
    s=rep(s,a,(H/"render-crt.inc").read_text()+"\n"+a+'''
    const ImportShim render_crt[]={
        {"msvcr100.dll","sscanf_s",ARGC_CDECL,ssss_sscanf_s},
        {"user32.dll","wsprintfW",ARGC_CDECL,ssss_wsprintf_w}
    };
    imports_register(render_crt,sizeof render_crt/sizeof render_crt[0]);
''');p.write_text(s)
    p=H/"audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"render-crt-abi.inc").read_text()+"\n"+a))
    print("SSSS_RENDER_CRT_APPLIED: D3DX9 CTAB COM and float register setters, secure scanf, bounded wsprintfW",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=pathlib.Path);main(p.parse_args().kit)
