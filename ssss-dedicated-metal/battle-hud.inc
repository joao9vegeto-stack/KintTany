// Observe the scene transition only. No writes to draw state or image data.
namespace ssss_hud {
struct State { bool arena=false, interface_seen=false; unsigned intro=0,quiet=0; uint32_t face=0; float face_x=0; };
static State& state(){static State s;return s;}
static void observe(const HostD9Draw& d){
    auto& st=state();
    if((d.vs_key==0xf19a7681a32906cfull&&d.ps_key==0xdc0b07ad26e3e0cbull)||
       (d.vs_key==0xb3ae7744564c4a3bull&&d.ps_key==0xb4c4b7940dd44630ull))st.arena=true;
    if(d.vs_key!=0xb8fdd0223c4fd49dull||d.ps_key!=0xfffd2936117f9729ull||
       d.primitive!=5||d.primitive_count!=2||d.stream[0].stride!=28||
       d.index_buffer||d.inline_indices||d.start||d.base_vertex)return;
    // A 128x128 HUD quad from a 256x256 texture ends intro pacing,
    // independent of character, game language and texture ID.
    auto* tex=com_get(d.sampler_texture[0]);
    if(!tex||tex->width!=256||tex->height!=256)return;
    const uint8_t *p=d.inline_vertices;size_t bytes=d.inline_bytes;
    if(d.stream[0].buffer){
        auto*vb=com_get(d.stream[0].buffer);if(!vb)return;
        p=resource_bytes(vb);bytes=vb->blob.size();
    }
    size_t off=d.stream[0].offset;
    if(!p||off>bytes||bytes-off<112)return;
    auto get=[&](int i){float f;memcpy(&f,p+off+i,4);return f;};
    if(get(28)-get(0)==128.f&&get(60)-get(4)==128.f&&
       get(48)-get(20)==.75f&&get(80)-get(24)==.75f){st.interface_seen=true;st.face=tex->id;st.face_x=get(0);}
}
static bool end(){
    auto& s=state();
    if(s.arena){s.quiet=0;if(s.intro<360)++s.intro;}
    else if(++s.quiet>=8)s.intro=0;
    if(s.interface_seen)s.intro=360;
    bool active=s.arena&&s.intro<360;
    s.interface_seen=false;s.arena=false;
    return active;
}
}
