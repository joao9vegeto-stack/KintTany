"""Device fidelity: connect actual persisted display settings, integer shader
registers and programmable clip planes to Metal, rather than no-op APIs."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Device fidelity seam changed: "+a[:150])
    return s.replace(a,b,1)
def apply(k):
    p=k/"host/sdl/main.cpp";s=p.read_text()
    s="#include <fstream>\n"+s
    a="    ssss_play_started_ns=os_monotonic_ns();"
    s=rep(s,a,a+r'''
    // The old launcher persisted preferences without ever applying them.
    int mode=2,fps=0,hdr=0,hud=1;
    std::ifstream settings(host_layout().profile_dir+"/ssss-display-request.txt");
    if(!(settings>>mode>>fps>>hdr>>hud)){mode=2;fps=0;hdr=0;hud=1;}
    mode=std::clamp(mode,0,4);
    const char* modes[]={"0","1","2","3","4"};
    os_setenv("RECOMP_SSSS_MODE",modes[mode]);
    os_setenv("RECOMP_SSSS_HUD",hud?"1":"0");
    os_setenv("RECOMP_D3D9_SCALE","1");
    // Shorter output period: the original game supplies 800-frame packets.
    // Preserve an explicit operator override and log the negotiated SDL size.
    setenv("RECOMP_AUDIO_FRAMES","512",0);
    setenv("RECOMP_AUDIO_AHEAD","1024",0);
    fprintf(stderr,"SSSS_DISPLAY_REQUEST mode=%d fps_request=%d hud=%d hdr_request=%d\n",mode,fps,int(hud!=0),hdr);
''')
    p.write_text(s)
    p=k/"host/present_thread.cpp";s=p.read_text()
    a='''                performance_overlay.draw(device, cb, drawable, drawable_desc.width,
                                         drawable_desc.height, snapshot, ts, mods_display_overlay(),
                                         mods_display_fps());'''
    s=rep(s,a,"")
    a='''                if (controls_view.wanted)
                    controls_overlay.draw(device, cb, drawable, drawable_desc.width,
                                          drawable_desc.height, controls_view);'''
    s=rep(s,a,a+'''
                int hud_mode=mods_display_overlay();
                if(const char*requested=getenv("RECOMP_SSSS_HUD"))hud_mode=(*requested=='1')?1:0;
                performance_overlay.draw(device,cb,drawable,drawable_desc.width,
                    drawable_desc.height,snapshot,ts,hud_mode,mods_display_fps());''')
    p.write_text(s)

    p=k/"dx/d3d9.cpp";s=p.read_text()
    s="#include <cstdlib>\n"+s
    a="void D9_GetAdapterModeCount(X86 *c) {"
    s=rep(s,a,r'''// Offer the selected real 16:9 guest mode, rather than secretly allowing
// the game to choose the largest enumerated 2560x1600 mode.
static bool ssss_requested_mode(uint32_t&w,uint32_t&h){
    const char*e=std::getenv("RECOMP_SSSS_MODE");
    if(!e||e[0]<'0'||e[0]>'4'||e[1])return false;
    static constexpr uint32_t modes[][2]={{854,480},{1280,720},{1920,1080},{2560,1440},{3840,2160}};
    w=modes[e[0]-'0'][0];h=modes[e[0]-'0'][1];return true;
}
'''+a)
    a='''    set_eax(c, arg(c, 1) || (!version8 && arg(c, 2) != 22) ? 0'''
    s=rep(s,a,'''    uint32_t w=0,h=0;
    if(!version8&&ssss_requested_mode(w,h)){
        set_eax(c,arg(c,1)||arg(c,2)!=22?0:1);return;
    }
'''+a)
    a='''    if (arg(c, 1) || !out || !gm_fits(out, 16) ||
        (version8 ? index != 0 : arg(c, 2) != 22 || index >= std::size(adapter_modes))) {'''
    s=rep(s,a,'''    uint32_t w=0,h=0;
    if(!version8&&ssss_requested_mode(w,h)){
        if(arg(c,1)||arg(c,2)!=22||index||!out||!gm_fits(out,16)){com_ret(c,D3DERR_INVALIDCALL);return;}
        put_display_mode(out,w,h);com_ret(c,D3D_OK9);return;
    }
'''+a)
    a='''    win32_display_mode(&w, &h, &bpp);
    put_display_mode(out, w, h);'''
    s=rep(s,a,'''    win32_display_mode(&w, &h, &bpp);
    auto*factory=this_d3d9(c);
    if(factory&&factory->d3d_version==9)ssss_requested_mode(w,h);
    put_display_mode(out, w, h);''')
    a="D9_STUB(SetClipPlane, 3)\nD9_STUB(GetClipPlane, 3)"
    s=rep(s,a,r'''static void ssss_clip_plane(X86*c,bool write){
    auto*dev=this_device9(c);uint32_t index=arg(c,1),data=arg(c,2);
    if(!dev||index>=6||data<0x10000u||!gm_valid(data,16)){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    auto&pl=d9_pipeline(dev->id);
    if(write)memcpy(pl.clip_plane[index],gm_ptr(data),16);
    else memcpy(gm_ptr(data),pl.clip_plane[index],16);
    com_ret(c,D3D_OK9);
}
void Dev_SetClipPlane(X86*c){ssss_clip_plane(c,true);}
void Dev_GetClipPlane(X86*c){ssss_clip_plane(c,false);}''')
    a="D9_STUB(SetVertexShaderConstantI, 4)\nD9_STUB(GetVertexShaderConstantI, 4)"
    s=rep(s,a,r'''static void ssss_shader_int(X86*c,bool pixel,bool write){
    auto*dev=this_device9(c);uint32_t start=arg(c,1),data=arg(c,2),count=arg(c,3);
    if(!dev||start>16||count>16-start||(count&&(data<0x10000u||!gm_valid(data,count*16u)))){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    auto&pl=d9_pipeline(dev->id);auto*regs=pixel?pl.pint:pl.vint;
    if(count){
        if(write)memcpy(regs+start,gm_ptr(data),count*16u);
        else memcpy(gm_ptr(data),regs+start,count*16u);
    }
    com_ret(c,D3D_OK9);
}
void Dev_SetVertexShaderConstantI(X86*c){ssss_shader_int(c,false,true);}
void Dev_GetVertexShaderConstantI(X86*c){ssss_shader_int(c,false,false);}''')
    s=rep(s,"D9_STUB(SetPixelShaderConstantI, 4)\nD9_STUB(GetPixelShaderConstantI, 4)",'''void Dev_SetPixelShaderConstantI(X86*c){ssss_shader_int(c,true,true);}
void Dev_GetPixelShaderConstantI(X86*c){ssss_shader_int(c,true,false);}''')
    a="    memcpy(d.pbool,pl.pbool,sizeof d.pbool);"
    s=rep(s,a,a+'''
    memcpy(d.vint,pl.vint,sizeof d.vint);memcpy(d.pint,pl.pint,sizeof d.pint);
    memcpy(d.clip_plane,pl.clip_plane,sizeof d.clip_plane);
    // D3D9 programmable planes are in homogeneous output clip space.
    // Fixed function uses world-space equations and is not yet supported.
    d.clip_mask=pl.vs_object?(pl.rs[152]&63u):0u;''')
    p.write_text(s)
    p=k/"dx/d3d9_pipeline.h";s=p.read_text()
    a="    uint32_t vbool[16] = {}, pbool[16] = {};"
    p.write_text(rep(s,a,a+"\n    int32_t vint[16][4]={},pint[16][4]={};\n    float clip_plane[6][4]={};"))
    p=k/"dx/host_d9.h";s=p.read_text()
    a="    uint32_t vbool[16], pbool[16];"
    p.write_text(rep(s,a,a+"\n    int32_t vint[16][4],pint[16][4];\n    float clip_plane[6][4];uint32_t clip_mask;"))
    p=k/"dx/d3d9_shadergen.cpp";s=p.read_text()
    s=rep(s,'                fail("integer constant i" + std::to_string(s.index) + " without defi");','''                if(lang==Lang::MSL&&s.index<16&&!s.rel)
                    return "float4(ic["+std::to_string(s.index)+"])";
                fail("integer constant i" + std::to_string(s.index) + " without defi");''')
    a=r'constant uint *b [[buffer(18)]]) {\n"'
    s=rep(s,a,r'constant uint *b [[buffer(18)]], constant int4 *ic [[buffer(19)]], constant float4 *planes [[buffer(20)]], constant uint &clip_mask [[buffer(21)]]) {\n"')
    a='constant uint *b [[buffer(2)]]";'
    s=rep(s,a,'constant uint *b [[buffer(2)]], constant int4 *ic [[buffer(3)]]";')
    a='''    float fog;
    float fogz;
};
struct D9VSParams'''
    s=rep(s,a,'''    float fog;
    float fogz;
    float4 clip0;
    float2 clip1;
};
struct D9VSParams''')
    a=r'         "    o.pos = opos;\n"'
    s=rep(s,a,a+r'''
         "    o.clip0 = float4(1.0); o.clip1 = float2(1.0);\n"
         "    for(uint j=0;j<4;++j) if(clip_mask & (1u<<j)) o.clip0[j]=dot(opos,planes[j]);\n"
         "    for(uint j=0;j<2;++j) if(clip_mask & (1u<<(j+4))) o.clip1[j]=dot(opos,planes[j+4]);\n"''')
    a=r'''         "    float4 odepth = float4(vin.pos.z);\n";'''
    s=rep(s,a,r'''         "    float4 odepth = float4(vin.pos.z);\n"
         "    if(any(vin.clip0 < float4(0.0)) || any(vin.clip1 < float2(0.0))) discard_fragment();\n";''')
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="        [enc_ setVertexBytes:d.vbool length:sizeof d.vbool atIndex:18];"
    s=rep(s,a,a+'''
        [enc_ setVertexBytes:d.vint length:sizeof d.vint atIndex:19];
        [enc_ setVertexBytes:d.clip_plane length:sizeof d.clip_plane atIndex:20];
        [enc_ setVertexBytes:&d.clip_mask length:sizeof d.clip_mask atIndex:21];''')
    a="        [enc_ setFragmentBytes:d.pbool length:sizeof d.pbool atIndex:2];"
    s=rep(s,a,a+"\n        [enc_ setFragmentBytes:d.pint length:sizeof d.pint atIndex:3];")
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="    wr32(data,1);\n    CHECK(call_method(dev,113,{3,data,1})==0);"
    s=rep(s,a,r'''    for(const auto pair:{std::array<uint32_t,2>{96,97},{111,112}}){
        for(unsigned i=0;i<4;++i)wr32(data+4*i,0xfffffffeu+i);
        CHECK(call_method(dev,pair[0],{15,data,1})==0);
        CHECK(call_method(dev,pair[1],{15,out,1})==0);
        CHECK(!std::memcmp(gm_ptr(data),gm_ptr(out),16));
        CHECK(call_method(dev,pair[0],{15,data,2})!=0);
        CHECK(call_method(other,pair[1],{15,out,1})==0);
        for(unsigned i=0;i<4;++i)CHECK(rd32(out+4*i)==0);
    }
    for(unsigned j=0;j<4;++j)wr32(data+4*j,0x3f800000u+j);
    CHECK(call_method(dev,55,{5,data})==0);
    CHECK(call_method(dev,56,{5,out})==0);
    CHECK(!std::memcmp(gm_ptr(data),gm_ptr(out),16));
    CHECK(call_method(dev,55,{6,data})!=0);
    CHECK(call_method(other,56,{5,out})==0);
    for(unsigned i=0;i<4;++i)CHECK(rd32(out+4*i)==0);
'''+a)
    p.write_text(s)
    print("SSSS_DEVICE_FIDELITY_READY selected_guest_mode, real_FPS_HUD, runtime_int_constants, programmable_clip_planes",flush=True)
