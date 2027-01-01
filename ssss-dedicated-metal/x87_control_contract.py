"""Install scoped x87 conversion repair and private vertex-input census."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("X87/geometry seam changed: "+a[:150])
    return s.replace(a,b,1)
def precision(k):
    """Direct3D 9 selects single x87 precision on the thread that creates a
    device, unless the game asks to preserve its floating-point state."""
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"        c->fpu_cw = uint16_t(c->fpu_cw | 0x3fu);\n",
        "        c->fpu_cw = uint16_t((c->fpu_cw | 0x3fu) & ~0x0300u);\n")
    p.write_text(s)
    # The kit's own test recorded the omission; expect Direct3D's result.
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    p.write_text(rep(s,"(behavior & 2 ? 0x0360 : 0x037f)","(behavior & 2 ? 0x0360 : 0x007f)"))
def kit(k):
    precision(k)
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    # Actual first indexed vertex/stream data and WVP registers; bounded,
    # CI-only. This is not a synthesized geometry or altered shader.
    a="        // Geometry.\n        for (int i = 0; i < 8; ++i) {"
    s=rep(s,a,r'''#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        // Actual GUI shader seen in build 41. Trace all matching draws
        // independently of the world-geometry deduplication and its cap.
        if(recomp_env("SSSS_FIRST_FRAME")&&presents_>=2250&&presents_%45==1&&
           vs_key==0xb8fdd0223c4fd49dull&&ps_key==0xfffd2936117f9729ull){
            if(ssss_hud_frame_!=presents_){ssss_hud_frame_=presents_;ssss_hud_draws_=0;}
            if(ssss_hud_draws_<384){
                const auto&st=d.stream[0];
                const uint8_t*ptr=d.inline_vertices;size_t size=d.inline_bytes;
                if(st.buffer){auto it=buffers_.find(st.buffer);
                    if(it!=buffers_.end()){ptr=it->second.shadow.data();size=it->second.shadow.size();}
                    else{ptr=nullptr;size=0;}}
                const uint8_t*idxptr=d.inline_indices;size_t idxsize=d.inline_index_bytes;
                if(d.index_buffer){auto it=buffers_.find(d.index_buffer);
                    if(it!=buffers_.end()){idxptr=it->second.shadow.data();idxsize=it->second.shadow.size();}
                    else{idxptr=nullptr;idxsize=0;}}
                fprintf(stderr,"SSSS_HUD_DRAW frame=%llu seq=%u rt=%u texture=%u prim=%u count=%u start=%u base=%d stride=%u offset=%u indexed=%u decl=",
                    (unsigned long long)presents_,++ssss_hud_draws_,d.target.color[0].id,d.sampler_texture[0],
                    d.primitive,d.primitive_count,d.start,int(d.base_vertex),st.stride,st.offset,unsigned(d.index_buffer||d.inline_indices));
                for(unsigned j=0;d.decl&&j<std::min(d.decl_size,128u);++j)fprintf(stderr,"%02x",d.decl[j]);
                uint64_t nv=d.primitive==4?uint64_t(d.primitive_count)*3:
                    (d.primitive==5||d.primitive==6)?uint64_t(d.primitive_count)+2:uint64_t(d.primitive_count);
                if(ptr&&st.stride&&st.stride<=128){
                    for(uint64_t j=0;j<std::min<uint64_t>(nv,128);++j){
                        int64_t vi=int64_t(d.start)+j;
                        if(d.index_buffer||d.inline_indices){
                            uint64_t io=(uint64_t(d.start)+j)*d.index_size;
                            if(!idxptr||(d.index_size!=2&&d.index_size!=4)||io>idxsize||d.index_size>idxsize-io)break;
                            uint32_t ix=0;memcpy(&ix,idxptr+io,d.index_size);vi=int64_t(ix)+d.base_vertex;
                        }
                        if(vi<0)continue;
                        uint64_t off=uint64_t(st.offset)+uint64_t(vi)*st.stride;
                        if(off>size||st.stride>size-off)continue;
                        fprintf(stderr," v%llu=",(unsigned long long)j);
                        for(unsigned q=0;q<st.stride;++q)fprintf(stderr,"%02x",ptr[off+q]);
                    }
                }
                fprintf(stderr,"\n");
            }
        }
        if(recomp_env("SSSS_FIRST_FRAME")&&presents_>=900&&presents_%120==1){
            if(ssss_geometry_frame_!=presents_){ssss_geometry_frame_=presents_;ssss_geometry_keys_.clear();}
            uint64_t key=mix(mix(vs_key,ps_key),d.target.color[0].id);
            if(ssss_geometry_keys_.size()<64&&ssss_geometry_keys_.insert(key).second){
                int64_t index=d.start;bool have_index=true;
                if(d.index_buffer||d.inline_indices){
                    const uint8_t*ptr=d.inline_indices;size_t size=d.inline_index_bytes;
                    if(d.index_buffer){auto b=buffers_.find(d.index_buffer);
                        if(b!=buffers_.end()){ptr=b->second.shadow.data();size=b->second.shadow.size();}
                        else {ptr=nullptr;size=0;}
                    }
                    uint64_t off=uint64_t(d.start)*d.index_size;
                    if(ptr&&(d.index_size==2||d.index_size==4)&&off+d.index_size<=size){
                        uint32_t idx=0;memcpy(&idx,ptr+off,d.index_size);index=int64_t(idx)+d.base_vertex;
                    }else have_index=false;
                }
                fprintf(stderr,"SSSS_GEOMETRY_INPUT frame=%llu rt=%u vs=%016llx ps=%016llx prim=%u count=%u index=%lld valid=%u decl=",
                    (unsigned long long)presents_,d.target.color[0].id,(unsigned long long)vs_key,(unsigned long long)ps_key,d.primitive,d.primitive_count,(long long)index,unsigned(have_index));
                for(uint32_t j=0;d.decl&&j<std::min(d.decl_size,128u);++j)fprintf(stderr,"%02x",d.decl[j]);
                fprintf(stderr," c0-c4=");
                for(uint32_t j=0;d.vconst&&j<std::min(d.vconst_count,5u)*4;++j)fprintf(stderr,"%s%.9g",j?",":"",d.vconst[j]);
                fprintf(stderr," ps_bound=");
                for(unsigned reg:{0u,1u,2u,3u,4u,5u,6u,7u,16u,32u,48u,49u,50u,54u,55u,66u,77u,92u,108u,136u,137u}){
                    if(size_t(reg)*4+4>constants_.size())continue;
                    fprintf(stderr,"c%u:",reg);
                    for(unsigned j=0;j<4;++j)fprintf(stderr,"%s%.9g",j?",":"",constants_[reg*4+j]);
                    fprintf(stderr,";");
                }
                fprintf(stderr," pbool=%u,%u,%u,%u",d.pbool[0],d.pbool[1],d.pbool[2],d.pbool[3]);
                for(unsigned slot=0;slot<8;++slot)if(stream_mask_&(1u<<slot)){
                    const auto&st=d.stream[slot];const uint8_t*ptr=d.inline_vertices;size_t size=d.inline_bytes;
                    if(st.buffer){auto b=buffers_.find(st.buffer);
                        if(b!=buffers_.end()){ptr=b->second.shadow.data();size=b->second.shadow.size();}
                        else {ptr=nullptr;size=0;}
                    }
                    fprintf(stderr," s%u=%u+%u/%u:",slot,st.buffer,st.offset,st.stride);
                    int64_t v=(st.frequency&HOST_D9_STREAM_INSTANCE)?0:index;
                    if(have_index&&v>=0&&ptr){
                        uint64_t off=uint64_t(st.offset)+uint64_t(v)*st.stride;
                        if(off<size)for(uint64_t j=0;j<std::min<uint64_t>(64,std::min<uint64_t>(size-off,st.stride));++j)fprintf(stderr,"%02x",ptr[off+j]);
                    }
                }
                fprintf(stderr,"\n");
            }
        }
#endif
'''+a)
    s=rep(s,"    std::set<uint64_t> ssss_binding_keys_;","    std::set<uint64_t> ssss_binding_keys_;\n    uint64_t ssss_geometry_frame_=0;\n    std::set<uint64_t> ssss_geometry_keys_;\n    uint64_t ssss_hud_frame_=0;\n    unsigned ssss_hud_draws_=0;")
    p.write_text(s)
def probe(root):
    host=root/"ssss-host"
    shutil.copyfile(H/"x87-control.py",host/"x87_control.py")
    shutil.copyfile(H/"x87-control.h",host/"x87-control.h")
    p=host/"smoke.py";s=p.read_text()
    a="    expand(recovery)\n"
    s=rep(s,a,a+"    from x87_control import apply as repair_x87_control\n    repair_x87_control(recovery)\n")
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"integrate.py";s=p.read_text()
    a='''def write_registry(addrs):
    with (R/"native_registry.inc").open("w") as f:
        for a in sorted(addrs):f.write(f"extern void L_{a:08X}(CPU*);\\n")
        f.write("static const Entry registry[]={\\n")
        for a in sorted(addrs):f.write(f"{{0x{a:08X}u,L_{a:08X}}},\\n")
        f.write("};\\n")'''
    b='''def write_registry(addrs):
    marker=R/"x87-overrides.json"
    overrides=set(json.loads(marker.read_text())["addresses"]) if marker.exists() else set()
    if not overrides<=set(addrs):raise RuntimeError("x87 registry override outside native inventory")
    def symbol(a):return f"SSSS_X87_{a:08X}" if a in overrides else f"L_{a:08X}"
    with (R/"native_registry.inc").open("w") as f:
        for a in sorted(addrs):f.write(f"extern void {symbol(a)}(CPU*);\\n")
        f.write("static const Entry registry[]={\\n")
        for a in sorted(addrs):f.write(f"{{0x{a:08X}u,{symbol(a)}}},\\n")
        f.write("};\\n")'''
    s=rep(s,a,b)
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"host_bridge.cpp";s=p.read_text()
    s=rep(s,"w.sw=c.fpu_sw;","w.sw=(uint32_t)c.fpu_sw|((uint32_t)(uint16_t(c.fpu_cw)^0x037fu)<<16);")
    s=rep(s,"c.fpu_sw=(uint16_t)w.sw;","c.fpu_sw=(uint16_t)w.sw;c.fpu_cw=(uint16_t)((w.sw>>16)^0x037fu);")
    p.write_text(s)
    print("SSSS_X87_CONTROL_AND_GEOMETRY_CONTRACT_READY",flush=True)
