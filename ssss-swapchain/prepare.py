#!/usr/bin/env python3
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("swapchain seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"dx/com.h";s=p.read_text()
    s=rep(s,"    IF_COUNT\n","    IF_D3DSWAPCHAIN9,\n    IF_COUNT\n")
    s=rep(s,"    K_D3D9PS,\n","    K_D3D9PS,\n    K_D3D9SWAP,\n")
    s=rep(s,"    uint32_t d9_auto_depth = 0;","    uint32_t d9_auto_depth = 0;\n    uint32_t d9_swap_id = 0;\n    uint32_t d9_present[14] = {};")
    p.write_text(s)
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"D9_STUB(GetSwapChain, 3)",(H/"swap.inc").read_text())
    s=rep(s,"D9_STUB(CreateAdditionalSwapChain, 3)",'''void Dev_CreateAdditionalSwapChain(X86*c){
    uint32_t out=arg(c,2);
    if(out>=0x10000u&&gm_valid(out,4))wr32(out,0);
    com_ret(c,D3DERR_NOTAVAILABLE);
}''')
    a="        dev->bpp = 32;\n        dev->hwnd"
    s=rep(s,a,'''        dev->bpp = 32;
        if(!version8){
            memcpy(dev->d9_present,gm_ptr(present),56);
            dev->d3d_format=rd32(present+8)?rd32(present+8):22;
            dev->d3d_depth_format=rd32(present+40);
            dev->d9_present[2]=dev->d3d_format;
            if(!dev->d9_present[3])dev->d9_present[3]=1;
        }
        dev->hwnd''')
    a="    dev->width = rd32(present + 0);\n    dev->height = rd32(present + 4);\n    const bool version8"
    s=rep(s,a,'''    if(!gm_valid(present,dev->d3d_version==8?52:56)){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    if(dev->d3d_version==9){
        // Existing external swap-chain references prevent a destructive reset.
        if(com_get(dev->d9_swap_id)){com_ret(c,D3DERR_INVALIDCALL);return;}
        memcpy(dev->d9_present,gm_ptr(present),56);
        dev->d3d_format=rd32(present+8)?rd32(present+8):22;
        dev->d3d_depth_format=rd32(present+40);
        dev->d9_present[2]=dev->d3d_format;
        if(!dev->d9_present[3])dev->d9_present[3]=1;
    }
'''+a)
    a="void Dev_Present(X86 *c) {\n    ComObj *dev = this_device9(c);"
    s=rep(s,a,"void Dev_Present(X86 *c) { ssss_present_device(c,this_device9(c)); }\nstatic void ssss_present_device(X86 *c,ComObj *dev) {")
    a="    ComObj *s = make_surface(dev, w, h, fmt);\n    if (!s) {"
    s=rep(s,a,'''    // Validate the output slot, dimensions and bounded allocation before
    // allocating any surface. Never return success with an unwritten out pointer.
    if(!ssss_out(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);
    if(!w||!h||w>8192||h>8192||
       uint64_t(w)*h*format_bytes(fmt)>256ull*1024*1024){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    if(usage==USAGE_DEPTHSTENCIL&&fmt!=70&&fmt!=71&&fmt!=73&&fmt!=75&&fmt!=77&&fmt!=79&&fmt!=80&&fmt!=82&&fmt!=83){
        com_ret(c,D3DERR_NOTAVAILABLE);return;
    }
'''+a)
    a="    resource_usage()[s->id] = usage;\n    uint32_t view_ = d9_api_view(s, IF_D3DSURFACE9);"
    s=rep(s,a,"    resource_usage()[s->id] = usage;\n    s->d3d_usage=usage;\n    uint32_t view_ = d9_api_view(s, IF_D3DSURFACE9);")
    a='    com_bind(IF_D3DDEVICE9, K_D3D9DEVICE);'
    s=rep(s,a,a+'''
    static_assert(K_D3D9SWAP<64,"COM kind mask capacity");
    static const uint8_t swap_iid[16]=IID_BYTES(0x794950f2,0xadfc,0x458a,0x90,0x5e,0x10,0xa1,0x0b,0x0b,0x50,0x3b);
    com_define(IF_D3DSWAPCHAIN9,"d3d9.dll","IDirect3DSwapChain9",ssss_swap_methods,std::size(ssss_swap_methods));
    com_bind(IF_D3DSWAPCHAIN9,K_D3D9SWAP);
    com_register_iid(IF_D3DSWAPCHAIN9,swap_iid);
    com_set_destructor(K_D3D9SWAP,ssss_swap_destroy);''')
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="int main() {"
    s=rep(s,a,(H/"test.inc").read_text()+"\n"+a)
    a="    shader_contracts();"
    s=rep(s,a,'''    if(std::getenv("SSSS_SWAP_ONLY")){
        ssss_swap_test();
        call_method(factory,2);
        std::printf("SSSS_SWAPCHAIN_FOCUSED %d %d\\n",g_checks,g_failures);
        std::fflush(stdout);std::fflush(stderr);
        // This isolated diagnostic checks explicit COM releases, not process-wide teardown.
        std::_Exit(g_failures?1:0);
    }
    shader_contracts();
    ssss_swap_test();''')
    s=rep(s,"#include <array>","#include <array>\n#include <cstdlib>")
    p.write_text(s)
    p=k/"dx/CMakeLists.txt";s=p.read_text()
    a="set_tests_properties(d3d9_device_tests PROPERTIES LABELS nogame)"
    s=rep(s,a,'''set_tests_properties(d3d9_device_tests PROPERTIES LABELS nogame TIMEOUT 60)
add_test(NAME ssss_swapchain_focused COMMAND d3d9_device_tests WORKING_DIRECTORY ${POP_ROOT})
set_tests_properties(ssss_swapchain_focused PROPERTIES LABELS nogame TIMEOUT 30 ENVIRONMENT "SSSS_SWAP_ONLY=1")''')
    p.write_text(s)
    print("SSSS_SWAPCHAIN_OVERLAY_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path,required=True);main(p.parse_args().kit)
