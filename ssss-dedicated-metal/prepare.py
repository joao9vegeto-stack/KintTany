"""Replace only the generic smoke executable's foreign-game driver."""
from pathlib import Path
import argparse,shutil
H=Path(__file__).resolve().parent;ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Dedicated Metal seam changed: "+a[:100])
    return s.replace(a,b,1)
def graphics_contract(k):
    # Correct the observed packed texture format end-to-end and real getter outputs.
    p=k/'dx/d3d9.cpp';s=p.read_text()
    s=rep(s,"return f==21||f==22||f==36||f==113||f==116||dxt_block_bytes(f)!=0;","return f==21||f==22||f==31||f==36||f==113||f==116||dxt_block_bytes(f)!=0;")
    s=rep(s,"return fmt==21||fmt==22?4:fmt==36||fmt==113?8:fmt==116?16:0;","return fmt==21||fmt==22||fmt==31?4:fmt==36||fmt==113?8:fmt==116?16:0;")
    s=rep(s,"    }else if(fmt==36){for(unsigned i=0;i<4;++i)wr16(p+2*i,ssss_unorm(v[i],65535));}","    }else if(fmt==31){wr32(p,ssss_unorm(v[0],1023)|(ssss_unorm(v[1],1023)<<10)|(ssss_unorm(v[2],1023)<<20)|(ssss_unorm(v[3],3)<<30));}\n    else if(fmt==36){for(unsigned i=0;i<4;++i)wr16(p+2*i,ssss_unorm(v[i],65535));}")
    s=rep(s,"D9_STUB(GetVertexDeclaration, 2)","// D3D9 getters must write their outputs and AddRef returned objects.\nstatic bool ssss_get_range(uint32_t p,size_t n){return p>=0x10000u&&gm_valid(p,n);}\nstatic uint32_t ssss_get_binding(uint32_t id,ComIface iface,uint32_t out){\n    wr32(out,0);\n    if(!id)return D3D_OK9;\n    ComObj*o=com_get(id);\n    if(!o)return D3DERR_INVALIDCALL;\n    uint32_t view=d9_api_view(o,iface);\n    if(!view)return E_OUTOFMEMORY;\n    com_addref(o);wr32(out,view);return D3D_OK9;\n}\nvoid Dev_GetVertexDeclaration(X86*c){\n    ComObj*d=this_device9(c);uint32_t out=arg(c,1);\n    if(!d||!ssss_get_range(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}\n    com_ret(c,ssss_get_binding(d9_pipeline(d->id).declaration,IF_D3DVERTEXDECL9,out));\n}")
    s=rep(s,"D9_STUB(GetStreamSource, 5)","void Dev_GetStreamSource(X86*c){\n    ComObj*d=this_device9(c);uint32_t stream=arg(c,1),out=arg(c,2),off=arg(c,3),stride=arg(c,4);\n    if(!d||stream>=8||!ssss_get_range(out,4)||!ssss_get_range(off,4)||!ssss_get_range(stride,4)){\n        com_ret(c,D3DERR_INVALIDCALL);return;\n    }\n    const auto&st=d9_pipeline(d->id).stream[stream];\n    uint32_t hr=ssss_get_binding(st.vb,IF_D3DVERTEXBUFFER9,out);\n    wr32(off,st.offset);wr32(stride,st.stride);com_ret(c,hr);\n}")
    s=rep(s,"D9_STUB(GetIndices, 2)","void Dev_GetIndices(X86*c){\n    ComObj*d=this_device9(c);uint32_t out=arg(c,1);\n    if(!d||!ssss_get_range(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}\n    com_ret(c,ssss_get_binding(d9_pipeline(d->id).index_buffer,IF_D3DINDEXBUFFER9,out));\n}")
    s=rep(s,"D9_STUB(GetScissorRect, 2)","void Dev_GetScissorRect(X86*c){\n    ComObj*d=this_device9(c);uint32_t out=arg(c,1);\n    if(!d||out<0x10000u||!gm_valid(out,16)){com_ret(c,D3DERR_INVALIDCALL);return;}\n    memcpy(gm_ptr(out),d9_pipeline(d->id).scissor,16);com_ret(c,D3D_OK9);\n}")
    s=rep(s,"D9_STUB(GetVertexShaderConstantF, 4)","static void ssss_get_constants_f(X86*c,bool pixel){\n    ComObj*d=this_device9(c);uint32_t start=arg(c,1),out=arg(c,2),count=arg(c,3),limit=pixel?32u:256u;\n    if(!d||start>limit||count>limit-start||(count&&!ssss_get_range(out,size_t(count)*16))){\n        com_ret(c,D3DERR_INVALIDCALL);return;\n    }\n    auto&p=d9_pipeline(d->id);\n    if(count)memcpy(gm_ptr(out),(pixel?&p.pconst[0][0]:&p.vconst[0][0])+start*4,size_t(count)*16);\n    com_ret(c,D3D_OK9);\n}\nvoid Dev_GetVertexShaderConstantF(X86*c){ssss_get_constants_f(c,false);}")
    s=rep(s,"D9_STUB(GetPixelShaderConstantF, 4)","void Dev_GetPixelShaderConstantF(X86*c){ssss_get_constants_f(c,true);}")
    p.write_text(s)
    p=k/'host/gpu/metal/d3d9_metal.mm';s=p.read_text()
    s=rep(s,"MtlFormat format_info(uint32_t fmt, bool bc) {","// D3DFMT_A2B10G10R10 and Metal RGB10A2 use the same bit layout.\nstatic void ssss_rgb8(const uint8_t*src,uint8_t*dst,bool packed){\n    if(!packed){dst[0]=src[2];dst[1]=src[1];dst[2]=src[0];return;}\n    uint32_t x;memcpy(&x,src,4);\n    for(unsigned i=0;i<3;++i)dst[i]=uint8_t((((x>>(10*i))&1023u)*255u+511u)/1023u);\n}\nMtlFormat format_info(uint32_t fmt, bool bc) {\n    if(fmt==31){MtlFormat m;m.pixel=MTLPixelFormatRGB10A2Unorm;m.conv=Conv::Direct;m.bytes=4;return m;}")
    s=rep(s,"            case MTLPixelFormatBGRA8Unorm:\n            case MTLPixelFormatA8Unorm:","            case MTLPixelFormatBGRA8Unorm:\n            case MTLPixelFormatRGB10A2Unorm:\n            case MTLPixelFormatA8Unorm:")
    s=rep(s,"                rgb[i * 3] = bgra[i * 4 + 2];\n                rgb[i * 3 + 1] = bgra[i * 4 + 1];\n                rgb[i * 3 + 2] = bgra[i * 4];\n                lit += (bgra[i * 4] | bgra[i * 4 + 1] | bgra[i * 4 + 2]) > 8;","                ssss_rgb8(&bgra[i*4],&rgb[i*3],t.texture.pixelFormat==MTLPixelFormatRGB10A2Unorm);\n                lit += (rgb[i*3] | rgb[i*3+1] | rgb[i*3+2]) > 8;")
    s=rep(s,"        for (size_t i = 0; i < n; ++i) {\n            rgb[i * 3] = bgra[i * 4 + 2];\n            rgb[i * 3 + 1] = bgra[i * 4 + 1];\n            rgb[i * 3 + 2] = bgra[i * 4];\n        }","        for (size_t i = 0; i < n; ++i) {\n            ssss_rgb8(&bgra[i*4],&rgb[i*3],kept.pixelFormat==MTLPixelFormatRGB10A2Unorm);\n        }")
    s=rep(s,"        for (size_t i = 0, n = (size_t)w * h; i < n; ++i) {\n            rgb[i * 3] = bgra[i * 4 + 2];\n            rgb[i * 3 + 1] = bgra[i * 4 + 1];\n            rgb[i * 3 + 2] = bgra[i * 4];\n        }","        for (size_t i = 0, n = (size_t)w * h; i < n; ++i) {\n            ssss_rgb8(&bgra[i*4],&rgb[i*3],t.texture.pixelFormat==MTLPixelFormatRGB10A2Unorm);\n        }")
    p.write_text(s)
    p=k/'dx/tests/d3d9_device_tests.cpp';s=p.read_text()
    s=rep(s,"static void ssss_bool_test(){","static void ssss_getter_regression(){\n    const uint32_t dev=device(),out=sc(0x550),off=sc(0x554),stride=sc(0x558);\n    wr32(out,0xdeadbeef);CHECK(call_method(dev,88,{out})==0&&rd32(out)==0);\n    wr32(out,0xdeadbeef);CHECK(call_method(dev,105,{out})==0&&rd32(out)==0);\n    const uint32_t data[4]={1,2,3,4};\n    const uint32_t vb=buffer(dev,data,sizeof data),ib=buffer(dev,data,sizeof data,true);\n    CHECK(call_method(dev,100,{0,vb,4,8})==0);\n    CHECK(call_method(dev,101,{0,out,off,stride})==0&&rd32(out)==vb&&rd32(off)==4&&rd32(stride)==8);\n    if(rd32(out)==vb)call_method(vb,2);\n    CHECK(call_method(dev,104,{ib})==0);\n    CHECK(call_method(dev,105,{out})==0&&rd32(out)==ib);\n    if(rd32(out)==ib)call_method(ib,2);\n    CHECK(call_method(dev,101,{8,out,off,stride})!=0);\n    CHECK(call_method(dev,105,{0})!=0);\n    CHECK(call_method(dev,100,{0,0,0,0})==0);CHECK(call_method(dev,104,{0})==0);\n    call_method(vb,2);call_method(ib,2);\n    const uint32_t v=sc(0x600),ret=sc(0x640);\n    for(unsigned i=0;i<4;++i)wr32(v+4*i,0x3f800000u+i);\n    for(const auto pair:{std::array<uint32_t,2>{94,95},{109,110}}){\n        CHECK(call_method(dev,pair[0],{1,v,1})==0);\n        CHECK(call_method(dev,pair[1],{1,ret,1})==0);\n        CHECK(!std::memcmp(gm_ptr(v),gm_ptr(ret),16));\n        CHECK(call_method(dev,pair[1],{0,0,1})!=0);\n    }\n    call_method(dev,2);\n}\n"+"\nstatic void ssss_bool_test(){\n    ssss_getter_regression();")
    p.write_text(s)
    p=ROOT/'ssss-host/audit.cpp';s=p.read_text()
    p.write_text(rep(s,"        CHECK(invoke(c,dll,\"D3DXCreateTexture\",{dev,9000,4,1,0,21,1,out},8)!=0&&rd32(out)==0);","        CHECK(invoke(c,dll,\"D3DXCreateTexture\",{dev,8,4,1,1,31,0,out},8)==0);\n        tex=com_this(rd32(out));CHECK(tex&&tex->rmask==31&&tex->surfaces.size()==1);\n        if(tex){auto*s=com_get(tex->surfaces[0]);CHECK(s&&s->blob.size()==128);com_release(tex);}\n"+"        CHECK(invoke(c,dll,\"D3DXCreateTexture\",{dev,9000,4,1,0,21,1,out},8)!=0&&rd32(out)==0);"))
    print("SSSS_PACKED_FORMAT_AND_GETTERS_APPLIED",flush=True)
def fault_contract():
    # Read-only diagnostics: preserve real failures, never manufacture a pointer.
    p=ROOT/'ssss-host/host_bridge.cpp';s=p.read_text()
    s=rep(s,"extern \"C\" void* ssss_guest_ptr(uint32_t a,size_t n){","struct SsssImportReturn {uint32_t target,eax,ecx,esp;char name[96];};\nstatic thread_local SsssImportReturn ssss_returns[48];\nstatic thread_local unsigned ssss_return_seq=0;\nstatic void ssss_record_return(uint32_t target,const X86*c){\n    static thread_local const bool enabled=std::getenv(\"RECOMP_SSSS_FIRST_FRAME\")!=nullptr;\n    if(!enabled)return;\n    auto&r=ssss_returns[ssss_return_seq++%48u];r.target=target;r.eax=c->r[R_EAX];r.ecx=c->r[R_ECX];r.esp=c->r[R_ESP];\n    const char*n=imports_describe(target);snprintf(r.name,sizeof r.name,\"%s\",n?n:\"unknown\");\n}\nstatic void ssss_dump_returns(){\n    unsigned count=ssss_return_seq<48?ssss_return_seq:48;\n    for(unsigned i=0;i<count;++i){\n        const auto&r=ssss_returns[(ssss_return_seq-count+i)%48u];\n        fprintf(stderr,\"SSSS_IMPORT_RETURN target=%08x eax=%08x ecx=%08x esp=%08x name=%s\\n\",r.target,r.eax,r.ecx,r.esp,r.name);\n    }\n}\n"+"\nextern \"C\" void* ssss_guest_ptr(uint32_t a,size_t n){")
    s=rep(s,"    ssss_fault_trace();","    ssss_fault_trace();\n    ssss_dump_returns();")
    s=rep(s,"        ssss_bridge_fault(\"import return ABI mismatch\",a,c->r[R_ESP]);","        ssss_bridge_fault(\"import return ABI mismatch\",a,c->r[R_ESP]);\n    ssss_record_return(a,c);")
    p.write_text(s)
    # On the native runner, capture bounded original x86 instructions at the actual fault chain.
    import os,pefile,capstone
    exe=Path(os.environ['RUNNER_TEMP'])/'ssss-host/game/original/SSSS.exe'
    pe=pefile.PE(str(exe));base=pe.OPTIONAL_HEADER.ImageBase
    md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32)
    out=ROOT/'build-ssss-host/first-frame-fault-disasm.log';out.parent.mkdir(exist_ok=True)
    with out.open('w') as f:
        for va in (0x007fad10,0x00830700,0x0080c120,0x0086efd0):
            print(f'SSSS_FAULT_X86_ENTRY {va:08x}',file=f)
            for ins in md.disasm(pe.get_data(va-base,512),va,count=128):
                print(f'{ins.address:08x} {ins.mnemonic} {ins.op_str}',file=f)
    print('SSSS_FAULT_IMPORT_RETURN_AND_X86_DIAGNOSTICS_READY',flush=True)

def kit(k):
    p=k/"host/CMakeLists.txt";s=p.read_text()
    a='''    SOURCES \${HOST}/smoke_main.cpp \${HOST}/script.cpp \${HOST}/input.cpp \${HOST}/input_gate.cpp
            \${HOST}/input_touch.cpp \${HOST}/controls/vpad_host_api.cpp \${HOST}/sdl/keymap.cpp
            \${HOST}/page_overlay.cpp \${POP_PRESENT_SOURCES} \${HOST}/audio_math.cpp'''
    b='''    SOURCES \${HOST}/ssss_metal_main.cpp \${HOST}/input.cpp \${HOST}/input_gate.cpp
            \${HOST}/input_touch.cpp \${HOST}/controls/vpad_host_api.cpp \${HOST}/sdl/keymap.cpp
            \${HOST}/page_overlay.cpp \${POP_PRESENT_SOURCES} \${POP_AUDIO_SOURCES}'''
    a=a.replace("\\$","$");b=b.replace("\\$","$")
    s=rep(s,a,b)
    # Do not depend on the upstream game's script probe, if one is provided.
    s=rep(s,"  if(TARGET smoke_probe)\n    add_dependencies(pop_smoke smoke_probe)\n  endif()","  # Dedicated SSSS Metal host has no game-specific smoke-probe dependency.")
    p.write_text(s)
    shutil.copyfile(H/"main.cpp",k/"host/ssss_metal_main.cpp")
    block=s[s.index("  pop_host(pop_smoke GEN UI_LAYER"):s.index("  pop_link_sdl(pop_smoke)")]
    if "smoke_main.cpp" in block or "/script.cpp" in block or "ssss_metal_main.cpp" not in block:
        raise RuntimeError("Foreign game sources still linked")
    graphics_contract(k)
    print("SSSS_DEDICATED_METAL_TARGET_READY",flush=True)
def probe():
    p=ROOT/"ssss-first-frame/probe.py";s=p.read_text()
    s=rep(s,'    script=R/"first-frame.script";script.write_text("# No input: observe the original boot sequence.\\n")\n','')
    s=rep(s,'RECOMP_EXE=str(I.EXE),RECOMP_SSSS_FIRST_FRAME="1",','RECOMP_EXE=str(I.EXE),RECOMP_GPU_BACKEND="metal",RECOMP_SSSS_FIRST_FRAME="1",')
    s=rep(s,'[str(binary),"--script",str(script)]','[str(binary),str(I.EXE)]')
    s=rep(s,'hold_started=None;alive_after_frame_hold=False','hold_started=None;alive_after_frame_hold=False;hold_frame=0;late_frame=False')
    s=rep(s,'seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))','seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))\n                            if hold_started is not None and time.monotonic()-hold_started>=5 and n>hold_frame:late_frame=True')
    s=rep(s,'if hold_started is None:hold_started=time.monotonic()\n                    elif time.monotonic()-hold_started>=5 and len(frames)>=4:','if hold_started is None:hold_started=time.monotonic();hold_frame=frames[-1]["frame"]\n                    elif late_frame and len(frames)>=4:')
    s=rep(s,'|smoke: no renderer")','|smoke: no renderer|SSSS_DEDICATED_LOAD_FAILED|SSSS_DEDICATED_AUDIO_INIT_FAILED|SSSS_DEDICATED_WORKERS_OUTLIVED_SHUTDOWN")')
    s=rep(s,'and "GPU backend: metal" in full','and "GPU backend: metal" in full and "SSSS_DEDICATED_METAL_HOST:" in full')
    p.write_text(s);compile(s,str(p),"exec")
    # Print proper separate trace lines, not literal backslash-n sequences.
    for name in ("aot_bridge.c","host_bridge.cpp"):
        p=ROOT/"ssss-host"/name;s=p.read_text()
        lines=s.splitlines(keepends=True)
        for i,line in enumerate(lines):
            if any(x in line for x in ("SSSS_NATIVE_FAULT_TRACE","SSSS_FAULT_DISPATCH","SSSS_NATIVE_BACKTRACE","GUEST_MEMORY_FAULT")):
                lines[i]=line.replace(r"\\n",r"\n")
        p.write_text("".join(lines))
    fault_contract()
    print("SSSS_DEDICATED_METAL_PROBE_READY",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--probe",action="store_true");a=p.parse_args()
    if a.kit:kit(a.kit)
    elif a.probe:probe()
    else:p.error("Specify --kit or --probe")
