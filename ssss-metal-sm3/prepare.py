"""Real runtime bool registers and SM3 FOG semantics for Metal.
The draw snapshot carries the register values inline across the render queue.
No shader source or game executable is substituted."""
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Metal SM3 seam changed: "+a[:140])
    return s.replace(a,b,1)
def patch(k,path,edits):
    p=k/path;s=p.read_text()
    for a,b in edits:s=rep(s,a,b)
    p.write_text(s)
def main(k):
    patch(k,"dx/d3d9_pipeline.h",[
        ("    uint64_t vconst_serial = 0, pconst_serial = 0;","    uint64_t vconst_serial = 0, pconst_serial = 0;\n    uint32_t vbool[16] = {}, pbool[16] = {};")
    ])
    patch(k,"dx/host_d9.h",[
        ("    uint32_t pconst_count;","    uint32_t pconst_count;\n    // Owned values, not pointers: HostD9Draw is copied to the render queue.\n    uint32_t vbool[16], pbool[16];")
    ])
    patch(k,"dx/d3d9.cpp",[
        ("D9_STUB(SetVertexShaderConstantB, 4)\nD9_STUB(GetVertexShaderConstantB, 4)",(H/"bool-api.inc").read_text()),
        ("D9_STUB(SetPixelShaderConstantB, 4)\nD9_STUB(GetPixelShaderConstantB, 4)",""),
        ("static void gpu_draw(ComObj *dev, HostD9Draw &d) {\n    D9Pipeline &pl = d9_pipeline(dev->id);","static void gpu_draw(ComObj *dev, HostD9Draw &d) {\n    D9Pipeline &pl = d9_pipeline(dev->id);\n    memcpy(d.vbool,pl.vbool,sizeof d.vbool);\n    memcpy(d.pbool,pl.pbool,sizeof d.pbool);"),
        ('        {"IDirect3DDevice9::SetStreamSourceFreq"},\n','        // Must return the actual HRESULT for invalid stream/frequency arguments.\n')
    ])
    patch(k,"dx/d3d9_shadergen.cpp",[
        ('''                fail("pixel shader input usage " + std::to_string(d.usage));''','''                if (d.usage == 11 && d.usage_index == 0 && lang == Lang::MSL)
                    return "float4(vin.fog)"; // interpolated FOG, not TEXCOORD
                fail("pixel shader input usage " + std::to_string(d.usage));'''),
        ('''                fail("boolean constant b" + std::to_string(s.index) + " without defb");''','''                if (lang == Lang::MSL && s.index < 16 && !s.rel)
                    return "float4(b[" + std::to_string(s.index) + "] != 0u ? 1.0 : 0.0)";
                fail("boolean constant b" + std::to_string(s.index) + " without defb");'''),
        (r'constant D9VSParams &P [[buffer(17)]]) {\n"',r'constant D9VSParams &P [[buffer(17)]], constant uint *b [[buffer(18)]]) {\n"'),
        ('constant D9PSParams &P [[buffer(1)]]";','constant D9PSParams &P [[buffer(1)]], constant uint *b [[buffer(2)]]";')
    ])
    patch(k,"host/gpu/metal/d3d9_metal.mm",[
        ("        set_constants(true, d.vconst, d.vconst_count, vp);","        set_constants(true, d.vconst, d.vconst_count, vp);\n        [enc_ setVertexBytes:d.vbool length:sizeof d.vbool atIndex:18];"),
        ("        set_constants(false, d.pconst, d.pconst_count, pp);","        set_constants(false, d.pconst, d.pconst_count, pp);\n        [enc_ setFragmentBytes:d.pbool length:sizeof d.pbool atIndex:2];"),
        (r'fprintf(stderr, "d3d9 metal: a %s shader is not translated: %s\n",'+ "\n                    "+'pixel ? "pixel" : "vertex", why.c_str());',
         r'fprintf(stderr, "d3d9 metal: a %s shader is not translated: %s key=%016llx\n",'+ "\n                    "+'pixel ? "pixel" : "vertex", why.c_str(), (unsigned long long)code_key);')
    ])
    # Keep actual HRESULT and ordering in the initial device test; the known
    # asynchronous path lost HRESULTs and made the old instancing test race.
    # This correctness-first setting applies only to this iOS port.
    patch(k,"host/sdl/main.cpp",[
        ("    ssss_ios_session_log();","    ssss_ios_session_log();\n    setenv(\"RECOMP_CS\",\"0\",0);\n    fprintf(stderr,\"SSSS_D3D9_COMMAND_STREAM: synchronous startup (correctness-first)\\n\");".replace("startup (correctness-first)\n","startup (correctness-first)\\n"))
    ])
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    s=rep(s,"int main() {",(H/"abi-test.inc").read_text()+"\nint main() {")
    s=rep(s,'    if(std::getenv("SSSS_SWAP_ONLY")){','''    if(std::getenv("SSSS_BOOL_ONLY")){
        ssss_bool_test();
        call_method(factory,2);
        std::printf("SSSS_SHADER_BOOL_ABI %d %d\\n",g_checks,g_failures);
        std::fflush(stdout);std::fflush(stderr);
        std::_Exit(g_failures?1:0);
    }
    if(std::getenv("SSSS_SWAP_ONLY")){''')
    p.write_text(s)
    p=k/"dx/CMakeLists.txt";s=p.read_text()
    a='set_tests_properties(ssss_swapchain_focused PROPERTIES LABELS nogame TIMEOUT 30 ENVIRONMENT "SSSS_SWAP_ONLY=1")'
    p.write_text(rep(s,a,a+'''
add_test(NAME ssss_shader_bool_focused COMMAND d3d9_device_tests WORKING_DIRECTORY ${POP_ROOT})
set_tests_properties(ssss_shader_bool_focused PROPERTIES LABELS nogame TIMEOUT 30 ENVIRONMENT "SSSS_BOOL_ONLY=1;RECOMP_CS=0")'''.replace("\\\${","$\{")))
    print("SSSS_METAL_SM3_OVERLAY_APPLIED",flush=True)
def package():
    p=ROOT/"ssss-host/package.py";s=p.read_text()
    s=rep(s,'DEST="1qM8iM2Rz3mb_CZ9QhCrWWouBepxdhFVA"','DEST="1w02sCxTSGaeOdK6l9D9UMBNd-Agxfnil"')
    s=rep(s,"SSSS2iOS-real-assets-test-{","SSSS2iOS-metal-shader-test-{")
    s=rep(s,"SSSS2iOS-real-assets-test.pending","SSSS2iOS-metal-shader-test.pending")
    p.write_text(s);compile(s,str(p),"exec")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--package",action="store_true");a=p.parse_args()
    if a.package:package()
    elif a.kit:main(a.kit)
    else:p.error("Specify --kit or --package")
