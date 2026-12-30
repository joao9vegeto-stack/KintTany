"""Follow-up on the three Build 14 device logs; keep prior gates intact."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Battle contract seam changed: "+a[:120])
    return s.replace(a,b,1)
def kit_contract(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    begin=s.index("// System-memory to default-pool 2D texture transfer, including mip levels.")
    end=s.index("// The device's own back buffer and depth buffer, made on first ask and kept.",begin)
    s=s[:begin]+(H/"texture-transfer.inc").read_text()+"\n"+s[end:]
    s=rep(s,"D9_STUB(UpdateSurface, 5)","void Dev_UpdateSurface(X86*c);")
    a="    tex->pal_flags = arg(c, 2) ? arg(c, 2) : 1; // levels, reusing a field cubes do not use"
    s=rep(s,a,"    tex->pal_flags=arg(c,2);\n    if(!tex->pal_flags){tex->pal_flags=1;for(uint32_t n=edge;n>1;n>>=1)++tex->pal_flags;}\n    tex->pal_flags=std::min(tex->pal_flags,16u);")
    # Offscreen surfaces carry the requested pool (it was ignored).
    # swapchain/prepare.py has already set d3d_usage on this seam.
    a="    resource_usage()[s->id] = usage;\n    s->d3d_usage=usage;\n    uint32_t view_ = d9_api_view(s, IF_D3DSURFACE9);"
    s=rep(s,a,a.replace("    uint32_t view_","    s->d3d_pool=out_index==5?arg(c,4):0;\n    uint32_t view_"))
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="    if(src)call_method(src,2);if(dst)call_method(dst,2);call_method(dev,2);"
    s=rep(s,a,(H/"texture-transfer-tests.inc").read_text()+"\n"+a)
    p.write_text(s)
    # Distinguish the true XAudio class from WMI and record the exact
    # failed GUID. No false success or provider is ever returned.
    p=k/"dx/com.cpp";s=p.read_text()
    a="    if (!cls) {\n        log_once("
    s=rep(s,a,'''    if (!cls) {
        static unsigned ssss_missing_classes=0;
        if(ssss_missing_classes++<64){
            fprintf(stderr,"SSSS_COM_CLASS_MISSING clsid=%08x-%04x-%04x-",rd32(clsid),rd16(clsid+4),rd16(clsid+6));
            for(unsigned i=8;i<16;++i)fprintf(stderr,"%02x",rd8(clsid+i));
            fprintf(stderr," iid=%08x-%04x-%04x-",rd32(riid),rd16(riid+4),rd16(riid+6));
            for(unsigned i=8;i<16;++i)fprintf(stderr,"%02x",rd8(riid+i));
            fprintf(stderr,"\n");
        }
        log_once(''')
    # Escape the literal newline inside the generated C++ string.
    s=s.replace('fprintf(stderr,"\n");\n        }\n        log_once','fprintf(stderr,"\\n");\n        }\n        log_once')
    p.write_text(s)
    from xaudio27_prepare import apply
    apply(k,ROOT)
    from render_recovery import apply as render_apply
    render_apply(k)
    from fidelity_contract import apply as fidelity_apply
    fidelity_apply(k)
    from shader_depth_contract import graphics_contract
    graphics_contract(k)
    from global_contract import graphics_global
    graphics_global(k)
    print("SSSS_BATTLE_TEXTURE_CONTRACT_READY",flush=True)
def probe_contract():
    p=ROOT/"ssss-host/native_recovery.py";s=p.read_text()
    a='                if a not in mandatory and ("AOT_UNSUPPORTED_INSTRUCTION" in body or "AOT_INVALID_FALLTHROUGH" in body):'
    s=rep(s,a,'''                from trap_policy import unsupported_non_breakpoint
                if a not in mandatory and unsupported_non_breakpoint(body):''')
    p.write_text(s);compile(s,str(p),"exec")
    shutil.copyfile(H/"trap_policy.py",ROOT/"ssss-host/trap_policy.py")
    print("SSSS_BATTLE_AOT_POLICY_READY",flush=True)
