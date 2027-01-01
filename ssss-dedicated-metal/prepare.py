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
def observed_d3d_contract(k):
    # These methods were observed returning success without results in run 52643332486.
    p=k/'dx/com.h';s=p.read_text()
    s=rep(s,"    IF_COUNT\n};","    IF_D3DSTATEBLOCK9,\n    IF_COUNT\n};")
    # Swapchain already extends ComKind; use the actual ordered overlay seam.
    s=rep(s,"    K_D3D9SWAP,\n","    K_D3D9SWAP,\n    K_SSSS_STATEBLOCK,\n")
    p.write_text(s)
    p=k/'dx/d3d9.cpp';s=p.read_text()
    s=rep(s,"D9_STUB(GetDisplayMode, 3)",r"""void Dev_GetDisplayMode(X86*c){
    auto*d=this_device9(c);uint32_t out=arg(c,2);
    if(!d||arg(c,1)||out<0x10000u||!gm_valid(out,16)){com_ret(c,D3DERR_INVALIDCALL);return;}
    put_display_mode(out,d->width?d->width:640,d->height?d->height:480);
    wr32(out+12,d->d3d_format?d->d3d_format:22);com_ret(c,D3D_OK9);
}""")
    s=rep(s,"D9_STUB(UpdateTexture, 3)","void Dev_UpdateTexture(X86*c);")
    s=rep(s,"D9_STUB(CreateStateBlock, 3)\nD9_STUB(BeginStateBlock, 1)\nD9_STUB(EndStateBlock, 2)",r"""void Dev_CreateStateBlock(X86*c);
void Dev_BeginStateBlock(X86*c){com_ret(c,D3DERR_NOTAVAILABLE);}
void Dev_EndStateBlock(X86*c){
    uint32_t out=arg(c,1);if(out>=0x10000u&&gm_valid(out,4))wr32(out,0);
    com_ret(c,D3DERR_NOTAVAILABLE);
}""")
    s=rep(s,"// The device's own back buffer and depth buffer, made on first ask and kept.",r"""// System-memory to default-pool 2D texture transfer, including mip levels.
void Dev_UpdateTexture(X86*c){
    auto*d=this_device9(c);auto*a=com_this(arg(c,1));auto*b=com_this(arg(c,2));
    if(!d||!a||!b||a==b||a->kind!=K_D3D9TEXTURE||b->kind!=K_D3D9TEXTURE||
       a->dev_d3d!=d->id||b->dev_d3d!=d->id||a->rmask!=b->rmask||a->caps||b->caps||
       a->d3d_pool!=2||b->d3d_pool!=0||b->surfaces.empty()||a->surfaces.size()<b->surfaces.size()){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    size_t first=a->surfaces.size()-b->surfaces.size();
    for(size_t i=0;i<b->surfaces.size();++i){
        auto*x=com_get(a->surfaces[first+i]);auto*y=com_get(b->surfaces[i]);
        if(!x||!y||x->width!=y->width||x->height!=y->height||x->pitch!=y->pitch||
           x->blob.size()!=y->blob.size()||x->lock_count||y->lock_count||
           x->blob.empty()||!resource_bytes(x)||!resource_bytes(y)){
            com_ret(c,D3DERR_INVALIDCALL);return;
        }
    }
    for(size_t i=0;i<b->surfaces.size();++i){
        auto*x=com_get(a->surfaces[first+i]);auto*y=com_get(b->surfaces[i]);
        memcpy(resource_bytes(y),resource_bytes(x),x->blob.size());
        if(resource_bytes(y)!=y->blob.data())memcpy(y->blob.data(),resource_bytes(x),x->blob.size());
        gpu_after_unlock(y,0,(uint32_t)y->blob.size());d9_raster_invalidate(y->id);
    }
    com_ret(c,D3D_OK9);
}

// The device's own back buffer and depth buffer, made on first ask and kept.""")
    s=rep(s,"static const ComMethod g_query9[] = {",r"""// A real COM object for D3DSBT_ALL, with retained resources and capture/apply.
struct SsssBlock {D9Pipeline pipe;d9ffp::FixedState fixed;std::vector<uint32_t> refs;};
static std::map<uint32_t,SsssBlock>& ssss_blocks(){
    static auto*m=new std::map<uint32_t,SsssBlock>();return *m;
}
static void ssss_drop_refs(SsssBlock&b){
    auto refs=std::move(b.refs);b.refs.clear();
    for(auto id:refs)if(auto*r=com_get(id))com_release(r);
}
static void ssss_capture(ComObj*o,ComObj*d){
    SsssBlock next;next.pipe=d9_pipeline(d->id);next.fixed=fixed_state(d->id);
    auto hold=[&](uint32_t id){if(auto*r=com_get(id)){com_addref(r);next.refs.push_back(id);}};
    hold(next.pipe.vs_object);hold(next.pipe.ps_object);hold(next.pipe.declaration);hold(next.pipe.index_buffer);
    for(auto id:next.pipe.sampler_tex)hold(id);
    for(auto&st:next.pipe.stream)hold(st.vb);
    auto&old=ssss_blocks()[o->id];ssss_drop_refs(old);old=std::move(next);
}
static void ssss_block_destroy(ComObj*o){
    auto i=ssss_blocks().find(o->id);
    if(i!=ssss_blocks().end()){ssss_drop_refs(i->second);ssss_blocks().erase(i);}
    if(auto*d=com_get(o->dev_d3d))com_release(d);
}
void Dev_CreateStateBlock(X86*c){
    auto*d=this_device9(c);uint32_t out=arg(c,2),type=arg(c,1);
    if(out<0x10000u||!gm_valid(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);
    if(!d||type<1||type>3){com_ret(c,D3DERR_INVALIDCALL);return;}
    // Do not falsely advertise support for typed partial or recorded blocks.
    if(type!=1){com_ret(c,D3DERR_NOTAVAILABLE);return;}
    auto*o=com_new(K_SSSS_STATEBLOCK);
    if(!o){com_ret(c,E_OUTOFMEMORY);return;}
    o->dev_d3d=d->id;com_addref(d);
    uint32_t view=com_view(o,IF_D3DSTATEBLOCK9);
    if(!view){com_release(o);com_ret(c,E_OUTOFMEMORY);return;}
    ssss_capture(o,d);wr32(out,view);com_ret(c,D3D_OK9);
}
static void SsssBlock_Capture(X86*c){
    auto*o=com_this_arg(c);auto*d=o?com_get(o->dev_d3d):nullptr;
    if(!o||o->kind!=K_SSSS_STATEBLOCK||!d){com_ret(c,D3DERR_INVALIDCALL);return;}
    ssss_capture(o,d);com_ret(c,D3D_OK9);
}
static void SsssBlock_Apply(X86*c){
    auto*o=com_this_arg(c);auto*d=o?com_get(o->dev_d3d):nullptr;
    if(!o||o->kind!=K_SSSS_STATEBLOCK||!d){com_ret(c,D3DERR_INVALIDCALL);return;}
    auto i=ssss_blocks().find(o->id);
    if(i==ssss_blocks().end()){com_ret(c,D3DERR_INVALIDCALL);return;}
    auto&b=i->second;auto&pl=d9_pipeline(d->id);auto saved=b.pipe;
    // A D3D9 state block does not restore render/depth targets.
    memcpy(saved.color_target,pl.color_target,sizeof saved.color_target);
    for(unsigned n=0;n<16;++n){
        auto&held=set_textures()[d->id][n];uint32_t id=saved.sampler_tex[n];
        if(id!=held){
            if(auto*t=com_get(id))com_addref(t);
            if(auto*t=com_get(held))com_release(t);
            held=id;
        }
    }
    d9_bind_shader(d->id,false,saved.vs,saved.vs_key,saved.vs_object);
    d9_bind_shader(d->id,true,saved.ps,saved.ps_key,saved.ps_object);
    for(unsigned n=0;n<8;++n)d9_api_stream(d,n,com_get(saved.stream[n].vb),saved.stream[n].offset,saved.stream[n].stride);
    d9_api_indices(d,com_get(saved.index_buffer));d->current_viewport=saved.declaration;
    d->back_obj=saved.stream[0].vb;d->lock_off=saved.stream[0].offset;d->rate=saved.stream[0].stride;
    d->texture_handle=saved.sampler_tex[0];
    saved.label=nullptr;pl=std::move(saved);pl.states_changed();
    pl.vconst_serial=d9_const_serial();pl.pconst_serial=d9_const_serial();
    fixed_state(d->id)=b.fixed;com_ret(c,D3D_OK9);
}
static const ComMethod ssss_stateblock9[]={
    {"QueryInterface",3,com_QueryInterface},{"AddRef",1,com_AddRef},{"Release",1,com_Release},
    {"GetDevice",2,Res_GetDevice},{"Capture",1,SsssBlock_Capture},{"Apply",1,SsssBlock_Apply}
};
static const ComMethod g_query9[] = {""")
    s=rep(s,'    com_bind(IF_D3DQUERY9, K_D3D9QUERY);',r"""    com_bind(IF_D3DQUERY9, K_D3D9QUERY);
    com_define(IF_D3DSTATEBLOCK9,"d3d9.dll","IDirect3DStateBlock9",ssss_stateblock9,std::size(ssss_stateblock9));
    static_assert(K_SSSS_STATEBLOCK<64,"COM kind mask capacity");
    com_bind(IF_D3DSTATEBLOCK9,K_SSSS_STATEBLOCK);
    static const uint8_t stateblock_iid[16]=IID_BYTES(0xb07c4fe5,0x310d,0x4ba8,0xa2,0x3c,0x4f,0x0f,0x20,0x6f,0x21,0x8b);
    com_register_iid(IF_D3DSTATEBLOCK9,stateblock_iid);
    com_set_destructor(K_SSSS_STATEBLOCK,ssss_block_destroy);""")
    p.write_text(s)
    p=k/'dx/tests/d3d9_device_tests.cpp';s=p.read_text()
    s=rep(s,"static void ssss_getter_regression(){",r"""static void ssss_observed_regression(){
    uint32_t dev=device(),out=sc(0x700),val=sc(0x740);
    CHECK(call_method(dev,8,{0,out})==0&&rd32(out)==8&&rd32(out+4)==8&&rd32(out+8)==60);
    CHECK(call_method(dev,8,{1,out})!=0);
    CHECK(call_method(dev,57,{7,1})==0);
    wr32(out,0xdeadbeef);CHECK(call_method(dev,59,{1,out})==0);
    uint32_t block=rd32(out);CHECK(block&&block!=0xdeadbeef);
    if(block&&block!=0xdeadbeef){
        CHECK(call_method(dev,57,{7,0})==0);CHECK(call_method(block,5)==0);
        CHECK(call_method(dev,58,{7,val})==0&&rd32(val)==1);
        CHECK(call_method(dev,57,{7,0})==0);CHECK(call_method(block,4)==0);
        CHECK(call_method(dev,57,{7,1})==0);CHECK(call_method(block,5)==0);
        CHECK(call_method(dev,58,{7,val})==0&&rd32(val)==0);
        CHECK(call_method(block,3,{val})==0&&rd32(val)==dev);call_method(dev,2);
        call_method(block,2);
    }
    CHECK(call_method(dev,59,{0,out})!=0&&rd32(out)==0);
    CHECK(call_method(dev,59,{1,0})!=0);
    CHECK(call_method(dev,23,{4,4,1,0,21,2,out,0})==0);uint32_t src=rd32(out);
    CHECK(call_method(dev,23,{4,4,1,0,21,0,out,0})==0);uint32_t dst=rd32(out);
    auto*a=com_this(src);auto*b=com_this(dst);
    CHECK(a&&b&&!a->surfaces.empty()&&!b->surfaces.empty());
    if(a&&b&&!a->surfaces.empty()&&!b->surfaces.empty()){
        auto*x=com_get(a->surfaces[0]);auto*y=com_get(b->surfaces[0]);CHECK(x&&y);
        if(x&&y){
            std::memset(x->blob.data(),0x5a,x->blob.size());
            CHECK(call_method(dev,31,{src,dst})==0);CHECK(x->blob==y->blob);
            CHECK(call_method(dev,31,{dst,src})!=0);
        }
    }
    if(src)call_method(src,2);if(dst)call_method(dst,2);call_method(dev,2);
}
static void ssss_getter_regression(){
    ssss_observed_regression();""")
    p.write_text(s)
    print("SSSS_OBSERVED_D3D_CONTRACTS_READY",flush=True)

def fault_contract():
    # Read-only diagnostics: preserve real failures, never manufacture a pointer.
    p=ROOT/'ssss-host/host_bridge.cpp';s=p.read_text()
    s=rep(s,"extern \"C\" void* ssss_guest_ptr(uint32_t a,size_t n){","struct SsssImportReturn {uint32_t target,eax,ecx,esp;char name[96];};\nstatic thread_local SsssImportReturn ssss_returns[48];\nstatic thread_local unsigned ssss_return_seq=0;\nstatic void ssss_record_return(uint32_t target,const X86*c){\n    static thread_local const bool enabled=std::getenv(\"RECOMP_SSSS_FIRST_FRAME\")!=nullptr;\n    if(!enabled)return;\n    auto&r=ssss_returns[ssss_return_seq++%48u];r.target=target;r.eax=c->r[R_EAX];r.ecx=c->r[R_ECX];r.esp=c->r[R_ESP];\n    const char*n=imports_describe(target);snprintf(r.name,sizeof r.name,\"%s\",n?n:\"unknown\");\n}\nstatic void ssss_dump_returns(){\n    unsigned count=ssss_return_seq<48?ssss_return_seq:48;\n    for(unsigned i=0;i<count;++i){\n        const auto&r=ssss_returns[(ssss_return_seq-count+i)%48u];\n        fprintf(stderr,\"SSSS_IMPORT_RETURN target=%08x eax=%08x ecx=%08x esp=%08x name=%s\\n\",r.target,r.eax,r.ecx,r.esp,r.name);\n    }\n}\n"+"\nextern \"C\" void* ssss_guest_ptr(uint32_t a,size_t n){")
    s=rep(s,"    ssss_fault_trace();","    ssss_fault_trace();\n    ssss_dump_returns();")
    s=rep(s,"        ssss_bridge_fault(\"import return ABI mismatch\",a,c->r[R_ESP]);","        ssss_bridge_fault(\"import return ABI mismatch\",a,c->r[R_ESP]);\n    ssss_record_return(a,c);")
    # Preserve the actual caller return address for platform imports. No guest state changes.
    s=rep(s,"    if(kind!=1){",'''    if(n&&(!strncmp(n,"steam_api.dll!",14)||!strncmp(n,"ssss.localuser!",15)||!strncmp(n,"ssss.localstats!",16)||!strncmp(n,"ssss.localapps!",15))){
        static thread_local unsigned platform_calls=0;
        uint32_t sp=c->r[R_ESP];
        if((platform_calls++<128||kind!=1)&&sp>=0x10000u&&gm_valid(sp,4)){
            fprintf(stderr,"SSSS_PLATFORM_CALL name=%s return=%08x class=%d\\n",n,rd32(sp),kind);fflush(stderr);
        }
    }
    if(kind!=1){''')
    p.write_text(s)
    # On the native runner, capture bounded original x86 instructions at the actual fault chain.
    import os,pefile,capstone
    exe=Path(os.environ['RUNNER_TEMP'])/'ssss-host/game/original/SSSS.exe'
    pe=pefile.PE(str(exe));base=pe.OPTIONAL_HEADER.ImageBase
    md=capstone.Cs(capstone.CS_ARCH_X86,capstone.CS_MODE_32)
    out=ROOT/'build-ssss-host/first-frame-fault-disasm.log';out.parent.mkdir(exist_ok=True)
    with out.open('w') as f:
        for va in (0x007fad10,0x00830700,0x0080c120,0x0086efd0,0x007d9baa,0x0071e720,0x0071ea40,0x00c4b3e0,0x00c74180,0x004b3120,0x00c77ab0,0x00c456ba,0x00c4846d,0x006f8670,0x006f8ee2,0x0043f610,0x0044e466,0x00d09230,0x005354d9):
            print(f'SSSS_FAULT_X86_ENTRY {va:08x}',file=f)
            for ins in md.disasm(pe.get_data(va-base,2048),va,count=512):
                print(f'{ins.address:08x} {ins.mnemonic} {ins.op_str}',file=f)
    # Battle HUD construction, for the portrait selection review. Stays on the
    # runner; only the private visual audit carries it, never a public artifact.
    hud=Path(os.environ['RUNNER_TEMP'])/'ssss-host/hud-selection.txt'
    with hud.open('w') as f:
        for lo,hi in ((0x403000,0x405800),(0x417000,0x418800),(0x444000,0x445000),(0x450000,0x450800),
                      (0x461000,0x461800),(0x48e000,0x48e800),(0x4ab000,0x4ab800),(0x5f4000,0x5fc000),(0x6ec000,0x6f8000)):
            raw=pe.get_data(lo-base,hi-lo);at=0
            while at<len(raw):
                start=at
                for ins in md.disasm(raw[at:],lo+at):
                    print(f'{ins.address:08x} {ins.mnemonic} {ins.op_str}',file=f);at=ins.address+ins.size-lo
                if at==start:print(f'{lo+at:08x} db {raw[at]:02x}',file=f);at+=1
    print('SSSS_FAULT_IMPORT_RETURN_AND_X86_DIAGNOSTICS_READY',flush=True)

def local_storage(k):
    # Reuse the already tested independent local Store; do not create a Steam client.
    (k/"ssss-platform").mkdir(exist_ok=True)
    shutil.copyfile(ROOT/"ssss-platform/local.hpp",k/"ssss-platform/local.hpp")
    p=ROOT/"ssss-host/compat.inc";s=p.read_text();a="static void ssss_local_shutdown(X86*c){"
    p.write_text(rep(s,a,(H/"local-storage.inc").read_text()+"\n"+a+"\n    ssss_save_reset();"))
    p=k/"runtime/imports.cpp";s=p.read_text();a="    ssss_local_social_init();"
    p.write_text(rep(s,a,a+"\n    extern void ssss_local_storage_init();\n    ssss_local_storage_init();"))
    p=ROOT/"ssss-host/integrate.py";s=p.read_text();a='||t.name=="SteamFriends"'
    p.write_text(rep(s,a,a+'||t.name=="SteamRemoteStorage"'))
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    s=rep(s,'"SteamNetworking","SteamRemoteStorage"','"SteamNetworking"')
    a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    s=rep(s,a,(H/"local-storage-abi.inc").read_text()+"\n"+a)
    p.write_text("#include <filesystem>\n#include <cstdlib>\n"+s)
    p=ROOT/"ssss-seh/validate.py";s=p.read_text()
    p.write_text(rep(s,'assert s.get("authentication_required",0)==8','assert s.get("authentication_required",0)==7\nassert [r["status"] for r in rows if r["dll"]=="steam_api.dll" and r["name"]=="SteamRemoteStorage"]==["registered"]'))
    print("SSSS_LOCAL_STORAGE_OVERLAY_READY",flush=True)

def local_user_progress(k):
    shutil.copyfile(H/"local-progress.hpp",k/"ssss-platform/local-progress.hpp")
    p=ROOT/"ssss-host/compat.inc";s=p.read_text();a="static void ssss_local_shutdown(X86*c){"
    p.write_text(rep(s,a,(H/"local-user-progress.inc").read_text()+"\n"+(H/"local-apps.inc").read_text()+"\n"+a+"\n    ssss_up_reset();\n    ssss_apps_reset();"))
    p=k/"runtime/imports.cpp";s=p.read_text();a="    ssss_local_storage_init();"
    p.write_text(rep(s,a,a+"\n    extern void ssss_local_user_progress_init();\n    ssss_local_user_progress_init();\n    extern void ssss_local_apps_init();\n    ssss_local_apps_init();"))
    p=ROOT/"ssss-host/integrate.py";s=p.read_text();a='||t.name=="SteamRemoteStorage"'
    p.write_text(rep(s,a,a+'||t.name=="SteamUser"||t.name=="SteamUserStats"||t.name=="SteamApps"'))
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    s=rep(s,'"SteamAPI_Init","SteamUser","SteamApps","SteamClient",','"SteamAPI_Init","SteamClient",')
    s=rep(s,'"SteamUserStats","SteamMatchmaking","SteamNetworking"','"SteamMatchmaking","SteamNetworking"')
    # Earlier overlays expect SteamUser and SteamApps to be unresolved.
    # Update only the local accessors now registered; entitlement tests stay negative.
    s=rep(s,'||!strcmp(i.name,"SteamUser")','')
    s=rep(s,'||!strcmp(i.name,"SteamApps")','')
    s=rep(s,'CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamUser"))==0);','CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamUser"))==1);')
    s=rep(s,'CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamApps"))==0);','CHECK(ssss_import_class(imports_trampoline_for("steam_api.dll","SteamApps"))==1);')
    a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    coverage_test = '''
    {
        // Exact registry contract for all original platform imports.
        const char* blocked[]={"SteamAPI_Init","SteamClient","SteamMatchmaking","SteamNetworking"};
        unsigned seen=0,registered=0,unresolved=0;
        for(const auto&i:actual_imports){
            if(strcmp(i.dll,"steam_api.dll"))continue;
            ++seen;bool external=false;
            for(const char*n:blocked)if(!strcmp(i.name,n))external=true;
            const int actual=ssss_import_class(rd32(i.iat));
            CHECK(actual==(external?0:1));
            if(actual==1)++registered;else if(actual==0)++unresolved;
        }
        CHECK(seen==18&&registered==14&&unresolved==4);
        fprintf(stderr,"SSSS_PLATFORM_REGISTRY_CONTRACT %u %u %u\\n",seen,registered,unresolved);
    }
'''
    p.write_text(rep(s,a,(H/"local-user-progress-abi.inc").read_text()+"\n"+coverage_test+"\n"+a))
    p=ROOT/"ssss-seh/validate.py";s=p.read_text()
    p.write_text(rep(s,'assert s.get("authentication_required",0)==7','assert s.get("authentication_required",0)==4\nassert all([r["status"] for r in rows if r["dll"]=="steam_api.dll" and r["name"]==n]==["registered"] for n in ("SteamUser","SteamUserStats","SteamApps"))'))
    print("SSSS_LOCAL_USER_PROGRESS_OVERLAY_READY",flush=True)


def mobile_contract(k):
    from mobile_transition import apply
    apply(k)

def positional_read_contract(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    s="#if defined(__APPLE__) || (defined(__linux__) && !defined(__EMSCRIPTEN__))\n#include <unistd.h>\n#include <cerrno>\n#endif\n"+s
    s=rep(s,"    bool write_pending = false;","    bool write_pending = false;\n    bool ssss_overlapped = false;")
    s=rep(s,"    handles()[h].fd = fd;\n    handles()[h].path = host;","    handles()[h].fd = fd;\n    handles()[h].path = host;\n    handles()[h].ssss_overlapped = (arg(c,5)&0x40000000u)!=0;")
    a="    uint32_t buf = arg(c, 1), want = arg(c, 2), pread = arg(c, 3);"
    s=rep(s,a,a+"\n    uint32_t ov=arg(c,4);\n    if(pread && (pread<0x10000u||!gm_valid(pread,4))){set_last_error(87);set_eax(c,0);return;}\n    if(pread)wr32(pread,0);\n"+(H/"positional-read.inc").read_text())
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"positional-read-abi.inc").read_text()+"\n"+a))
    print("SSSS_POSITIONAL_READ_CONTRACT_READY",flush=True)

def ssss_expand_ctab(s):
    # Reviewed against uploaded SSSS2iOS-corrigir-CTAB(1).py and original EXE.
    # Local reflection: 106/106 synthetic, 652/652 in 14 original shaders,
    # 3908/3908 across 1201 captured shaders. Actual GPU validation pending.
    s=rep(s,"// Top-level reflection and flat float scalar/vector/matrix constants.","// Flat array reflection for samplers and float scalar/vector/matrix constants.")
    s=rep(s,"    uint32_t name=0,handle=0;","    uint32_t name=0,handle=0,first_child=UINT32_MAX;")
    s=rep(s,"    std::vector<SsssCtEntry> entries;","    std::vector<SsssCtEntry> entries;\n    // Keep GetDesc/GetConstant and SetDefaults limited to top-level entries.\n    std::vector<SsssCtEntry> children;\n    uint32_t handles=0;")
    s=rep(s,"static SsssCtEntry* ssss_ct_entry(SsssCt*t,uint32_t h){","// Flat CTAB arrays. RegisterCount can be smaller than Elements * stride.\n// D3DX still exposes the declared elements. The game tests each child's count.\nstatic unsigned ssss_ct_stride(const ssss::ctab::Constant& a){\n    const auto& k=a.type;\n    if(k.elements<=1||!k.members.empty())return 0;\n    if(a.regset==3&&k.cls==4)return 1;\n    if(a.regset==2&&k.kind==3&&k.cls<=3)\n        return k.cls==2?k.rows:k.cls==3?k.columns:1;\n    return 0;\n}\nstatic void ssss_ct_expand(SsssCt&t,SsssCtEntry&root){\n    const auto&a=root.c;\n    unsigned stride=ssss_ct_stride(a);\n    if(!stride)return;\n    root.first_child=uint32_t(t.children.size());\n    for(unsigned i=0;i<a.type.elements;++i){\n        auto item=a;\n        const unsigned off=i*stride;\n        const unsigned used=off<a.count?std::min<unsigned>(stride,a.count-off):0;\n        item.index=uint16_t(unsigned(a.index)+off);\n        item.count=uint16_t(used);\n        item.type.elements=1;\n        item.type.logical_bytes=4u*a.type.rows*a.type.columns;\n        item.default_offset=0;\n        if(a.default_offset&&a.regset==2&&used){\n            uint64_t pos=uint64_t(a.default_offset)+uint64_t(off)*16u;\n            if(pos+uint64_t(used)*16u<=t.size)item.default_offset=uint32_t(pos);\n        }\n        // An opaque 32-bit guest address inside the table allocation, never a host pointer.\n        const uint32_t token=t.handles+4u*uint32_t(t.children.size());\n        t.children.push_back({std::move(item),root.name,token,UINT32_MAX});\n    }\n}\nstatic SsssCtEntry* ssss_ct_at(SsssCt*t,SsssCtEntry*e,unsigned index){\n    if(!t||!e||index>=e->c.type.elements)return nullptr;\n    if(e->c.type.elements==1)return e;\n    if(e->first_child==UINT32_MAX)return nullptr;\n    const size_t pos=size_t(e->first_child)+index;\n    return pos<t->children.size()?&t->children[pos]:nullptr;\n}\nstatic SsssCtEntry* ssss_ct_entry(SsssCt*t,uint32_t h){")
    s=rep(s,"    for(auto&e:t->entries)if(e.handle==h)return &e;","    if(t->handles&&h>=t->handles&&size_t(h-t->handles)<4*t->children.size()){\n        const uint32_t delta=h-t->handles;\n        return (delta&3u)?nullptr:&t->children[delta/4u];\n    }\n    for(auto&e:t->entries)if(e.handle==h)return &e;")
    s=rep(s,"    for(auto&e:t->entries)if(e.c.name==name)return &e;","    for(auto&e:t->entries)if(e.c.name==name)return &e;\n    if(!name.empty()&&name.back()==']'){\n        const auto b=name.rfind('[');\n        if(b==std::string::npos||!b||b+2>=name.size())return nullptr;\n        unsigned i=0;\n        for(size_t j=b+1;j+1<name.size();++j){\n            const char ch=name[j];\n            if(ch<'0'||ch>'9')return nullptr;\n            i=i*10u+unsigned(ch-'0');\n            if(i>65535u)return nullptr;\n        }\n        for(auto&e:t->entries)if(e.c.name.size()==b&&name.compare(0,b,e.c.name)==0)\n            return ssss_ct_at(t,&e,i);\n    }")
    s=rep(s,"    auto*e=ssss_ct_entry(ssss_ct(c),arg(c,1));\n    // A single-element constant has its own handle. No fabricated child\n    // handles for arrays/structs until register packing is fully implemented.\n    set_eax(c,e&&e->c.type.elements==1&&!arg(c,2)?e->handle:0);","    auto*t=ssss_ct(c);\n    auto*parent=ssss_ct_entry(t,arg(c,1));\n    auto*e=ssss_ct_at(t,parent,arg(c,2));\n#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\n    static thread_local unsigned traced=0;\n    if(parent&&parent->c.name==\"asamp2D_Texture\"&&traced<4096){\n        ++traced;\n        fprintf(stderr,\"SSSS_CT_ARRAY_ELEMENT index=%u handle=%u register=%u count=%u\\n\",\n                arg(c,2),e?e->handle:0,e?unsigned(e->c.index):UINT32_MAX,e?unsigned(e->c.count):0u);\n    }\n#endif\n    set_eax(c,e?e->handle:0);")
    s=rep(s,"        for(auto&e:table.constants)total+=e.name.size()+1;","        size_t child_count=0;\n        for(const auto&e:table.constants){\n            total+=e.name.size()+1;\n            const unsigned stride=ssss_ct_stride(e);\n            if(stride){\n                if(unsigned(e.index)+(e.type.elements-1u)*stride>65535u||\n                   child_count+e.type.elements>32768u){set_eax(c,ssss_badimage);return;}\n                child_count+=e.type.elements;\n            }\n        }\n        const size_t child_base=(total+3u)&~size_t(3u);\n        if(child_count)total=child_base+4u*child_count;")
    s=rep(s,"        SsssCt t;t.raw=p;t.size=size;t.version=version;","        SsssCt t;t.raw=p;t.size=size;t.version=version;\n        t.handles=child_count?p+uint32_t(child_base):0;\n        t.children.reserve(child_count);")
    s=rep(s,"            t.entries.push_back({std::move(e),name,name});","            t.entries.push_back({std::move(e),name,name,UINT32_MAX});\n            ssss_ct_expand(t,t.entries.back());")
    return s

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
    observed_d3d_contract(k)
    from battle_contract import kit_contract
    kit_contract(k)
    local_storage(k)
    local_user_progress(k)
    mobile_contract(k)
    from device_fidelity import apply as fidelity_apply
    fidelity_apply(k)
    from navigation_contract import apply as navigation_apply
    navigation_apply(k)
    from visual_audit import kit as visual_kit
    visual_kit(k)
    from texture_geometry_contract import apply as texture_geometry
    texture_geometry(k)
    from metal_efficiency import apply as efficiency_apply
    efficiency_apply(k)
    from scene_fidelity import apply as scene_apply
    scene_apply(k)
    from scene_followup import apply as followup_apply
    followup_apply(k)
    from texture_binding_validation import apply as binding_apply
    binding_apply(k)
    from dx9_reference_contract import apply as reference_apply
    reference_apply(k)
    from x87_control_contract import kit as x87_kit
    x87_kit(k)
    positional_read_contract(k)
    # Scope this repair to the dedicated disposable kit.
    import hashlib
    ct_base=H.parent/"ssss-host/ctab-com.inc"
    if hashlib.sha256(ct_base.read_bytes()).hexdigest()!="72fe1513e802a697f8f53d57cfd3457fc256d07374d596d37d6578284b313c7e":
        raise RuntimeError("CTAB base source identity changed")
    ct_source=k/"dx/d3d9.cpp"
    ct_source.write_text(ssss_expand_ctab(ct_source.read_text()))
    from material_array_contract import apply as material_apply
    material_apply(k)
    from device_performance import apply as performance_apply
    performance_apply(k)
    from battle_runtime import kit as battle_kit
    battle_kit(k)
    from parallel_runtime import kit as parallel_kit
    parallel_kit(k)
    # Exercise the repaired production COM vtable in the existing Linux ABI suite.
    audit=H.parent/"ssss-host/audit.cpp"
    audit.write_text(rep(audit.read_text(),"            CHECK(!heap_owns(data));","            CHECK(!heap_owns(data));\n            // Actual CTAB COM array reflection, not a simulated shader bind.\n            wr32(src,0xffff0300u);wr32(ct+8,0xffff0300u);\n            wr16(ct+32,3);wr16(ct+34,0);\n            wr16(ct+48,4);wr16(ct+50,12);wr16(ct+52,1);wr16(ct+54,1);wr16(ct+56,16);\n            memcpy(gm_ptr(ct+80),\"ps_3_0\",7);\n            memcpy(gm_ptr(ct+88),\"asamp2D_Texture\",16);\n            for(unsigned count:{1u,2u,4u}){\n                wr16(ct+36,uint16_t(count));\n                CHECK(invoke(c,\"d3dx9_43.dll\",\"D3DXGetShaderConstantTableEx\",{src,0,out},3)==0);\n                view=rd32(out);CHECK(view&&com_this(view,IF_SSSS_CTAB));\n                if(!view||!com_this(view,IF_SSSS_CTAB))continue;\n                uint32_t root=call(8,{0,0});CHECK(root);\n                CHECK(call(5,{desc})==0&&rd32(desc+8)==1);\n                CHECK(call(6,{root,desc,0})==0&&rd32(desc+12)==count&&rd32(desc+32)==16);\n                for(unsigned j=0;j<16;++j){\n                    uint32_t child=call(10,{root,j});CHECK(child&&child!=root);\n                    CHECK(call(10,{root,j})==child);\n                    std::string name=\"asamp2D_Texture[\"+std::to_string(j)+\"]\";\n                    memcpy(gm_ptr(buf),name.c_str(),name.size()+1);\n                    CHECK(call(9,{0,buf})==child);\n                    CHECK(call(6,{child,desc,0})==0&&rd32(desc+8)==j&&rd32(desc+12)==(j<count?1u:0u)&&rd32(desc+32)==1);\n                    CHECK(call(7,{child})==j);\n                }\n                CHECK(call(10,{root,16})==0);\n                CHECK(call(2,{})==0);\n            }\n            // Matrix array with two active elements and one inactive element.\n            wr32(src,0xfffe0300u);wr32(ct+8,0xfffe0300u);\n            wr16(ct+32,2);wr16(ct+34,3);wr16(ct+36,8);\n            wr16(ct+48,2);wr16(ct+50,3);wr16(ct+52,4);wr16(ct+54,4);wr16(ct+56,3);\n            memcpy(gm_ptr(ct+80),\"vs_3_0\",7);memcpy(gm_ptr(ct+88),\"bones\",6);\n            CHECK(invoke(c,\"d3dx9_43.dll\",\"D3DXGetShaderConstantTableEx\",{src,0,out},3)==0);\n            view=rd32(out);CHECK(view&&com_this(view,IF_SSSS_CTAB));\n            if(view&&com_this(view,IF_SSSS_CTAB)){\n                uint32_t root=call(8,{0,0});CHECK(root);\n                for(unsigned j=0;j<3;++j){\n                    uint32_t child=call(10,{root,j});CHECK(child&&child!=root);\n                    CHECK(call(6,{child,desc,0})==0&&rd32(desc+8)==3+4*j&&rd32(desc+12)==(j<2?4u:0u)&&rd32(desc+32)==1);\n                }\n                CHECK(call(10,{root,3})==0);\n                CHECK(call(2,{})==0);\n            }"))
    print("SSSS_CTAB_ARRAY_REFLECTION_READY",flush=True)
    print("SSSS_DEDICATED_METAL_TARGET_READY",flush=True)
def probe():
    p=ROOT/"ssss-first-frame/probe.py";s=p.read_text()
    s=rep(s,'    script=R/"first-frame.script";script.write_text("# No input: observe the original boot sequence.\\n")\n','')
    s=rep(s,'RECOMP_EXE=str(I.EXE),RECOMP_SSSS_FIRST_FRAME="1",','RECOMP_EXE=str(I.EXE),RECOMP_GPU_BACKEND="metal",RECOMP_SSSS_FIRST_FRAME="1",RECOMP_SSSS_MODE="1",RECOMP_D3D9_SCALE="1",RECOMP_SCHED="parallel",RECOMP_D3D9_FRAMES_AHEAD="1",RECOMP_FREE_RUN_STATS="1",')
    s=rep(s,'[str(binary),"--script",str(script)]','[str(binary),str(I.EXE)]')
    s=rep(s,'hold_started=None;alive_after_frame_hold=False','hold_started=None;alive_after_frame_hold=False;hold_frame=0;late_frame=False;last_frame=0;loading_reached=False;loading_return_time=None;loading_return_frame=0')
    s=rep(s,'seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))','seen.add(sig);frames.append(dict(frame=n,width=w,height=h,lit=lit,pixels=pixels,hash=sig))')
    s=rep(s,'if hold_started is None:hold_started=time.monotonic()\n                    elif time.monotonic()-hold_started>=5 and len(frames)>=4:','if hold_started is None:hold_started=time.monotonic();hold_frame=frames[-1]["frame"]\n                    elif late_frame and len(frames)>=4:')
    s=rep(s,'|smoke: no renderer")','|smoke: no renderer|SSSS_DEDICATED_LOAD_FAILED|SSSS_DEDICATED_AUDIO_INIT_FAILED|SSSS_DEDICATED_WORKERS_OUTLIVED_SHUTDOWN")')
    s=rep(s,'and "GPU backend: metal" in full','and "GPU backend: metal" in full and "SSSS_DEDICATED_METAL_HOST:" in full')
    s=rep(s,'    binary=R/"pop_smoke";assert binary.is_file(),str(binary)','''    binary=R/"pop_smoke";assert binary.is_file(),str(binary)
    with (O/"first-frame-native-disasm.log").open("w") as native:
        try:
            subprocess.run(["xcrun","lldb","-b","-o","target create "+str(binary),"-o","disassemble -n L_007FAD10","-o","disassemble -n L_00800DE0","-o","quit"],stdout=native,stderr=subprocess.STDOUT,timeout=45,check=False)
        except (OSError,subprocess.TimeoutExpired) as exc:
            print("Native disassembly unavailable:",exc,file=native)
''')
    # Keep observing the actual post-logo sequence. A static menu may be
    # valid; later GPU readbacks need not be distinct from each other.
    s=rep(s,'                    if bad.search(line):fatal=line.strip()','                    if bad.search(line):fatal=line.strip()\n                    if "SSSS_DEVICE_LOADING_TARGET_REACHED" in line:loading_reached=True\n                    if "SSSS_DEVICE_LOADING_TARGET_RETURNED 006f8670" in line and loading_return_time is None:\n                        loading_return_time=time.monotonic();loading_return_frame=last_frame;late_frame=False')
    s=rep(s,'                        if pixels==w*h and lit>=max(1,pixels//1000) and sig not in seen and (not frames or n>frames[-1]["frame"]):','                        if pixels==w*h and lit>=max(1,pixels//1000):\n                            last_frame=max(last_frame,n)\n                            if hold_started is not None and time.monotonic()-hold_started>=25 and n>hold_frame and loading_return_time is not None and time.monotonic()-loading_return_time>=15 and n>loading_return_frame:late_frame=True\n                        if pixels==w*h and lit>=max(1,pixels//1000) and sig not in seen and (not frames or n>frames[-1]["frame"]):')
    s=rep(s,'hold_frame=frames[-1]["frame"]','hold_frame=last_frame')
    s=rep(s,'fatal=fatal,exit_code=exit_code,','fatal=fatal,exit_code=exit_code,device_loading_target_observed=loading_reached,device_loading_target_returned=loading_return_time is not None,post_loading_frame_verified=late_frame,last_nonblack_frame=last_frame,minimum_frame_hold_seconds=25,')
    s=rep(s,'RECOMP_SMOKE_SECONDS="180"','RECOMP_SMOKE_SECONDS="300"')
    s=rep(s,'while time.monotonic()-started<180:','while time.monotonic()-started<300:')
    s=s.replace('s / 180s','s / 300s')
    p.write_text(s);compile(s,str(p),"exec")
    # Print proper separate trace lines, not literal backslash-n sequences.
    for name in ("aot_bridge.c","host_bridge.cpp"):
        p=ROOT/"ssss-host"/name;s=p.read_text()
        lines=s.splitlines(keepends=True)
        for i,line in enumerate(lines):
            if any(x in line for x in ("SSSS_NATIVE_FAULT_TRACE","SSSS_FAULT_DISPATCH","SSSS_NATIVE_BACKTRACE","GUEST_MEMORY_FAULT")):
                lines[i]=line.replace(r"\\n",r"\n")
        p.write_text("".join(lines))
    # Device runtime abort named this exact original x86 routine.
    p=ROOT/"ssss-host/aot_discover.py";s=p.read_text()
    s=rep(s,"0x004b6dd0,0x004b80d0)","0x004b6dd0,0x004b80d0,0x00c4b3e0,0x00c74180,0x00c77ab0,0x006f8670,0x0043f610,0x00d09230,0x00e79a00,0x00e79a30)")
    # Candidate family came from decoded direct calls in the original PE
    # and the actual missing-symbol census of Build 11. Rank it ahead of
    # speculative method-table candidates; never replace existing entries.
    a="    seeds,report=candidate_tables(entries,recovery.known,set(OBSERVED))"
    s=rep(s,a,a+'''
    from pathlib import Path
    from loading_family import LOADING_OPTIONAL, verify_loading_family
    verify_loading_family(recovery.pe, recovery.lf.md)
    loading=[a for a in LOADING_OPTIONAL if a not in recovery.known and a not in OBSERVED]
    from device_transition_audit import verify
    broader=verify(recovery)
    seeds=list(dict.fromkeys(loading+seeds+broader))[:MAX_OPTIONAL]
    report["global_direct_call_candidates"]=len(broader)+1
    report["global_direct_call_selected"]=[f"{a:08x}" for a in broader if a in seeds]
    report["device_loading_optional_candidates"]=[f"{a:08x}" for a in loading]
    report["selected_count"]=len(seeds)''')
    shutil.copyfile(H/"loading_family.py",ROOT/"ssss-host/loading_family.py")
    shutil.copyfile(H/"device_transition_audit.py",ROOT/"ssss-host/device_transition_audit.py")
    p.write_text(s);compile(s,str(p),"exec")
    # Ensure the two proven switch destinations are present, even if not
    # already present in the original base archive. They are not fake roots.
    p=ROOT/"ssss-host/smoke.py";s=p.read_text()
    s=rep(s,"    from aot_discover import OBSERVED,MAX_ROUNDS,discover","    from aot_discover import OBSERVED,MAX_ROUNDS,discover\n    from device_transition_audit import SWITCH_CASES")
    s=rep(s,"recovery.recover_many(OBSERVED,candidates)","recovery.recover_many(OBSERVED+SWITCH_CASES,candidates)")
    s=rep(s,"recovery.recover_many(OBSERVED)","recovery.recover_many(OBSERVED+SWITCH_CASES)")
    p.write_text(s);compile(s,str(p),"exec")
    p=ROOT/"ssss-host/aot_bridge.c";s=p.read_text()
    a="void dispatch(CPU*c,uint32_t a){"
    s=rep(s,a,a+'''
#ifdef SSSS_PORT_SCHED_POLL
    if(a==0x00c4b3e0u){
        static _Thread_local int reported;
        if(!reported){reported=1;fprintf(stderr,"SSSS_DEVICE_LOADING_TARGET_REACHED 00c4b3e0\\n");fflush(stderr);}
    }
#endif''')
    a='    if(ssss_aot_has(a)){registry[lookup(a)].fn(c);return;}'
    s=rep(s,a,'''    const size_t idx=lookup(a);
    if(idx<sizeof registry/sizeof registry[0]&&registry[idx].a==a){
        registry[idx].fn(c);
#ifdef SSSS_PORT_SCHED_POLL
        if(a==0x00c77ab0u||a==0x006f8670u){
            static _Thread_local unsigned returned;
            const unsigned bit=a==0x00c77ab0u?1u:2u;
            if(!(returned&bit)){returned|=bit;fprintf(stderr,"SSSS_DEVICE_LOADING_TARGET_RETURNED %08x\\n",a);fflush(stderr);}
        }
#endif
        return;
    }''')
    # Retain the existing fatal marker and record the guest registers at
    # this exact dispatch boundary, not the stale outer entrypoint.
    s=rep(s,'    fprintf(stderr,"UNRESOLVED_NATIVE_TARGET %08x\\n",a);abort();','    fprintf(stderr,"SSSS_NATIVE_MISS_CONTEXT target=%08x eip=%08x esp=%08x ecx=%08x\\n",a,c->eip,c->esp,c->ecx);\n    fprintf(stderr,"UNRESOLVED_NATIVE_TARGET %08x\\n",a);abort();')
    p.write_text(s)
    # Prior build remains immutable; use a separate private upload.
    p=ROOT/"ssss-host/package.py";s=p.read_text()
    s=rep(s,'DEST="1Rw_g5pUSIzBRJLiqimhFFOxzV7hO1pe7"','DEST="1aVLuBl0aik8u69zCysDlw4BsWK2TU2rb"')
    s=rep(s,"SSSS2iOS-first-frame-test.pending","SSSS2iOS-device-fidelity.pending")
    s=rep(s,"SSSS2iOS-first-frame-test-{","SSSS2iOS-device-fidelity-{")
    p.write_text(s);compile(s,str(p),"exec")
    # One same-archive repeat for a pure no-image timeout, not for a fatal
    # guest crash. Keep the failed log and never relax the real-frame gate.
    p=ROOT/"ssss-aot-closure/metal-retry.py";s=p.read_text()
    s=rep(s,"    ledger=[]","    ledger=[];black_retried=set()")
    a='        if not m:raise SystemExit("Metal probe failed for a non-recoverable reason: "+fatal)'
    s=rep(s,a,'''        if not m:
            digest=data.get("ios_archive_sha256")
            if (not fatal and data.get("elapsed_seconds",0)>=175 and data.get("real_metal") is True
                    and not data.get("distinct_frames") and digest and digest not in black_retried and attempt<8):
                black_retried.add(digest)
                shutil.copyfile(log,O/f"first-frame-metal-black-{attempt:02d}.log")
                shutil.copyfile(result,O/f"first-frame-black-{attempt:02d}.json")
                print("SSSS_METAL_BLACK_RETRY same archive; no validation bypass",flush=True)
                continue
            raise SystemExit("Metal probe failed for a non-recoverable reason: "+(fatal or "no qualifying live nonblack frames"))''')
    p.write_text(s);compile(s,str(p),"exec")
    # Reduce unbuffered log traffic on iPhone only. CI retains full traces,
    # unknown imports are ALWAYS logged, and periodic heartbeats stay active.
    p=ROOT/"ssss-host/host_bridge.cpp";s=p.read_text()
    # recomp_env is declared by the pinned platform header, not win32.h.
    s=rep(s,'#include "runtime/imports.h"','#include "runtime/imports.h"\n#include "platform/os.h"')
    a="    if(trace_imports++<4096||kind!=1||sample)"
    s=rep(s,a,'''#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    static thread_local const unsigned ssss_trace_limit=recomp_env("SSSS_VERBOSE_IMPORTS")?4096u:64u;
#else
    const unsigned ssss_trace_limit=4096u;
#endif
    if(trace_imports++<ssss_trace_limit||kind!=1||sample)''')
    # Diagnostics must not query the environment or clock millions of times.
    # Keep fatal paths unconditional and preserve full CI tracing.
    a='''    auto now=std::chrono::steady_clock::now();
    bool sample=now-last_sample>=std::chrono::seconds(2);
    if(sample)last_sample=now;'''
    s=rep(s,a,'''#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    bool sample=false;
    if((trace_imports&255u)==0||kind!=1){
        auto now=std::chrono::steady_clock::now();
        sample=now-last_sample>=std::chrono::seconds(2);
        if(sample)last_sample=now;
    }
#else
'''+a+'''
#endif''')
    s=rep(s,"    if(trace_entries++<512)",'''#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    static thread_local const unsigned ssss_entry_limit=recomp_env("SSSS_VERBOSE_IMPORTS")?512u:64u;
#else
    const unsigned ssss_entry_limit=512u;
#endif
    if(trace_entries++<ssss_entry_limit)''')
    p.write_text(s)
    # Require exact returned target and later live readbacks at packaging.
    p=ROOT/"ssss-metal-validation/gate.py";s=p.read_text()
    a='    f=failures(pre,assets,real,log,sha)'
    s=rep(s,a,a+'''
    if not (real.get("device_loading_target_returned") is True and real.get("post_loading_frame_verified") is True and "SSSS_DEVICE_LOADING_TARGET_RETURNED 00c77ab0" in log and "SSSS_DEVICE_LOADING_TARGET_RETURNED 006f8670" in log):
        f.append("device loading boundary not returned with later live Metal frames")''')
    p.write_text(s);compile(s,str(p),"exec")
    p=ROOT/"ssss-host/integrate.py";s=p.read_text()
    # Compile the exact device-only branch of the prepared bridge against
    # the actual iPhone SDK immediately after config generation, before AOT
    # recovery or Metal. No fake Apple defines in a Linux compilation.
    a='    ep,_=setup();lib=R/"libssss_aot.a"'
    s=rep(s,a,'''    ep,_=setup();lib=R/"libssss_aot.a"
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    run(["xcrun","--sdk","iphoneos","clang++","-target","arm64-apple-ios26.0",
         "-isysroot",sdk,"-std=c++20","-fsyntax-only",
         "-DSSSS_PORT_SCHED_POLL=1","-DSSSS_VC10_SCOPED=1",
         "-I"+str(K),"-I"+str(R/"preflight"),"-I"+str(R),
         "-I"+str(HERE),"-I"+str(HERE.parent/"ssss-jumps"),
         str(HERE/"host_bridge.cpp")],cwd=K)
    print("SSSS_IOS_BRIDGE_SYNTAX_OK",flush=True)''')
    a='    if len(addrs)<150512 or ep not in addrs:raise RuntimeError("Native registry regression")'
    s=rep(s,a,a+'''
    if not {0x00c4b3e0,0x00c74180,0x00c77ab0,0x006f8670,0x006f8744,0x006f87c7,0x0043f610,0x00d09230,0x00e79a00,0x00e79a30,0x00539830,0x00539890,0x005398f0,0x00539960,0x005399b0,0x00539a00,0x00c2bfdc,0x00c2c0dd,0x00c2bfc1,0x00c2bf62,0x00c2c242,0x00bed750,0x00d1bc00,0x00d1c2c5,0x00d1c06b,0x00d1bfad,0x00d1bfba,0x00d1bfcf,0x00d1bfef,0x00d1c12a,0x00d1c150,0x00d1c17f,0x00d1c017,0x00d1c1b8,0x00d1be28,0x00d1bc6d,0x00d1bc8c,0x00d1bcb5,0x00d1bcd3,0x00d1bcfb,0x00d1bd19,0x00d1bd3b,0x00d1bd61,0x00d1bd8c,0x00d1bdb7,0x00d1be7b,0x00d1beb3,0x00d1bf33,0x00d1bf5c,0x00d1c27e,0x00d1c235,0x00d1c23a,0x00d1c247,0x00d1c25e,0x00d1c1c0,0x00d1c1cf,0x00d1c1e7,0x00d1c039,0x00d1a829,0x00d19e84,0x00d19f0f,0x00d19f99}<=set(addrs):raise RuntimeError("Observed device loading roots missing")
    from loading_family import LOADING_OPTIONAL
    from device_transition_audit import MISSING
    report("global-direct-call-symbols.json",{"candidates":len(MISSING),"linked":[f"{a:08x}" for a in MISSING if a in addrs],"missing":[f"{a:08x}" for a in MISSING if a not in addrs]})
    report("loading-family-symbols.json",{"required_present":True,"optional_linked":[f"{a:08x}" for a in LOADING_OPTIONAL if a in addrs],"optional_missing":[f"{a:08x}" for a in LOADING_OPTIONAL if a not in addrs]})''')
    a='    if f"_L_{ep:08X}" not in nm or "_ssss_bridge_enter" not in nm:raise RuntimeError("Bridge not linked")'
    s=rep(s,a,a+'\n    if any(f"_L_{a:08X}" not in nm for a in (0x00c4b3e0,0x00c74180,0x00c77ab0,0x006f8670,0x006f8744,0x006f87c7,0x0043f610,0x00d09230,0x00e79a00,0x00e79a30,0x00539830,0x00539890,0x005398f0,0x00539960,0x005399b0,0x00539a00,0x00c2bfdc,0x00c2c0dd,0x00c2bfc1,0x00c2bf62,0x00c2c242,0x00bed750,0x00d1bc00,0x00d1c2c5,0x00d1c06b,0x00d1bfad,0x00d1bfba,0x00d1bfcf,0x00d1bfef,0x00d1c12a,0x00d1c150,0x00d1c17f,0x00d1c017,0x00d1c1b8,0x00d1be28,0x00d1bc6d,0x00d1bc8c,0x00d1bcb5,0x00d1bcd3,0x00d1bcfb,0x00d1bd19,0x00d1bd3b,0x00d1bd61,0x00d1bd8c,0x00d1bdb7,0x00d1be7b,0x00d1beb3,0x00d1bf33,0x00d1bf5c,0x00d1c27e,0x00d1c235,0x00d1c23a,0x00d1c247,0x00d1c25e,0x00d1c1c0,0x00d1c1cf,0x00d1c1e7,0x00d1c039,0x00d1a829,0x00d19e84,0x00d19f0f,0x00d19f99)):raise RuntimeError("Observed device loading root absent from iOS executable")')
    p.write_text(s);compile(s,str(p),"exec")
    from battle_contract import probe_contract
    probe_contract()
    from shader_depth_contract import aot_contract
    aot_contract(ROOT)
    from global_contract import aot_global
    aot_global(ROOT)
    from visual_audit import native as visual_native
    visual_native(ROOT)
    fault_contract()
    from collision_batch import apply as collision_apply
    collision_apply(ROOT)
    from resumable_aot import apply as resumable_apply
    resumable_apply(ROOT)
    from texture_binding_validation import probe as binding_probe
    binding_probe(ROOT)
    from x87_control_contract import probe as x87_probe
    x87_probe(ROOT)
    from dispatch_performance import native as dispatch_native
    dispatch_native(ROOT)
    from battle_runtime import native as battle_native
    battle_native(ROOT)
    from parallel_runtime import native as parallel_native
    parallel_native(ROOT)
    print("SSSS_DEDICATED_METAL_PROBE_READY",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--probe",action="store_true");a=p.parse_args()
    if a.kit:kit(a.kit)
    elif a.probe:probe()
    else:p.error("Specify --kit or --probe")
