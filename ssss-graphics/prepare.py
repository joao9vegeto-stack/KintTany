#!/usr/bin/env python3
"""Add explicit D3DX9 resource helpers to the real host, plus offline network state."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned graphics seam changed: "+a)
    return s.replace(a,b,1)
def main(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    a="static const ImportShim g_d3d9_exports[] = {"
    s=rep(s,a,(H/"texture.inc").read_text()+"\n"+a+'''
    {"d3dx9_43.dll","D3DXCreateTexture",8,ssss_create_empty<false>},
    {"d3dx9_43.dll","D3DXCreateCubeTexture",7,ssss_create_empty<true>},
    {"d3dx9_43.dll","D3DXCreateTextureFromFileInMemoryEx",15,ssss_dds_memory<false>},
    {"d3dx9_43.dll","D3DXCreateCubeTextureFromFileInMemoryEx",14,ssss_dds_memory<true>},''')
    p.write_text(s)
    p=k/"runtime/misc.cpp";s=p.read_text()
    a="void s_WSAGetLastError(X86 *c) {"
    s=rep(s,a,'''// This runtime has no network transport; report its actual offline state.
static void ssss_internet_state(X86*c){
    uint32_t p=arg(c,0);
    if(p&&p>=0x10000&&gm_valid(p,4))wr32(p,32u); // INTERNET_CONNECTION_OFFLINE
    set_eax(c,0);
}
'''+a)
    a='    {"WS2_32.dll", "WSAGetLastError", 0, s_WSAGetLastError},'
    s=rep(s,a,a+'\n    {"wininet.dll","InternetGetConnectedState",2,ssss_internet_state},')
    p.write_text(s)
    p=H.parent/"ssss-host/audit.cpp";s=p.read_text()
    s=rep(s,'#include "dx/dx.h"','#include "dx/dx.h"\n#include "dx/com.h"')
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    print("SSSS_OFFLINE_GRAPHICS_APPLIED: D3DX9 resource creation, legacy DDS memory, offline network state",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",required=True,type=pathlib.Path);main(p.parse_args().kit)
