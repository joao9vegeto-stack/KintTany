// Draw-local repair. Never change the game's sampler bindings or texture bytes.
// Texture handles are per session. Match original BC3 payloads and name UVs.
namespace ssss_hud {
constexpr uint64_t face[2]={0x716f3fb075cc616bull,0x41d54e369911c883ull};
constexpr uint64_t name[2]={0xb705b8894f84bf52ull,0x35944501fd8fb317ull};
constexpr uint64_t roster=0xc7e0db6e86eb52a7ull;
struct State {
    uint32_t grid=0;
    unsigned names=0,previous=0,reported=0;
    bool arena=false,interface_seen=false;
    unsigned intro=0,quiet=0;
    std::unordered_map<uint32_t,uint64_t> hashes;
};
static State &state(){static auto *s=new State;return *s;}
static uint64_t hash(const uint8_t *p,size_t size){
    uint64_t h=14695981039346656037ull;
    for(size_t i=0;i<size;i++)h=(h^p[i])*1099511628211ull;
    return h;
}
static void observe(ComObj* o,const uint8_t* p,size_t n){
    if(!p||o->kind!=K_D3D9TEXTURE||o->rmask!=0x35545844u||o->caps)return;
    if(!((o->width==256&&o->height==256&&n==65536)||
         (((o->width==1024&&o->height==2048)||(o->width==2048&&o->height==1024))&&n==2097152)))return;
    auto& st=state();
    uint64_t h=hash(p,n);
    st.hashes.erase(o->id);
    if(h==roster&&o->width==2048&&!st.grid){
        // Keep just one original selection atlas alive until device reset.
        st.grid=o->id;com_addref(o);
        fprintf(stderr,"SSSS_ROSTER_CAPTURE id=%u bytes=%zu\n",o->id,n);
    }
    for(unsigned i=0;i<2;++i)if(h==face[i]||h==name[i])st.hashes[o->id]=h;
}
static float get(const uint8_t* p){float f;memcpy(&f,p,4);return f;}
static void put(uint8_t* p,float f){memcpy(p,&f,4);}
static void fix(HostD9Draw& d,uint8_t (&copy)[112]){
    auto& st=state();
    if((d.vs_key==0xf19a7681a32906cfull&&d.ps_key==0xdc0b07ad26e3e0cbull)||
       (d.vs_key==0xb3ae7744564c4a3bull&&d.ps_key==0xb4c4b7940dd44630ull))st.arena=true;
    if(d.vs_key!=0xb8fdd0223c4fd49dull||d.ps_key!=0xfffd2936117f9729ull||
       d.primitive!=5||d.primitive_count!=2||d.stream[0].stride!=28||
       d.index_buffer||d.inline_indices||d.start||d.base_vertex)return;
    auto it=st.hashes.find(d.sampler_texture[0]);if(it==st.hashes.end())return;
    const uint8_t *p=d.inline_vertices;size_t bytes=d.inline_bytes;
    if(d.stream[0].buffer){
        auto*vb=com_get(d.stream[0].buffer);if(!vb)return;
        p=resource_bytes(vb);bytes=vb->blob.size();
    }
    size_t off=d.stream[0].offset;
    if(!p||off>bytes||bytes-off<112)return;
    p+=off;
    unsigned side=get(p)>640.f;
    if(it->second==name[side]){
        st.interface_seen=true;
        // The two Portuguese name strips use 60-pixel rows. Seiya=0, Ikki=4.
        if(get(p+20)==0.f&&get(p+24)==(side?240.f:0.f)/2048.f&&
           get(p+48)==.375f&&get(p+80)-get(p+24)==60.f/2048.f)st.names|=1u<<side;
        return;
    }
    if(it->second!=face[side]||!(st.previous&(1u<<side)))return;
    if(get(p)!=(side?1029.f:121.f)||get(p+28)-get(p)!=128.f||get(p+60)-get(p+4)!=128.f)return;
    for(int i=0;i<4;++i)
        if(get(p+28*i+20)!=((i&1)?.75f:0.f)||get(p+28*i+24)!=((i&2)?.75f:0.f))return;
    auto *grid=com_get(st.grid);
    if(!grid||grid->width!=2048||grid->height!=1024)return;
    // Original roster cells: 62x62 on a 63px pitch. Inset for bilinear sampling.
    memcpy(copy,p,112);
    for(int i=0;i<4;++i){
        put(copy+28*i+20,((side?252.f:0.f)+((i&1)?61.f:1.f))/2048.f);
        put(copy+28*i+24,((side?63.f:0.f)+((i&2)?61.f:1.f))/1024.f);
    }
    if(!(st.reported&(1u<<side))){
        fprintf(stderr,"SSSS_HUD_REPAIR side=%u old=%u atlas=%u tile=%u\n",
                side,d.sampler_texture[0],grid->id,side?22u:0u);
        st.reported|=1u<<side;
    }
    gpu_sync(grid);
    d.sampler_texture[0]=grid->id;
    d.stream[0].buffer=0;d.stream[0].offset=0;
    d.inline_vertices=copy;d.inline_bytes=112;
}
static bool end(){
    auto& s=state();
    s.previous=s.names;s.names=0;
    if(s.arena){s.quiet=0;if(s.intro<360)++s.intro;}
    else if(++s.quiet>=8){s.intro=0;s.reported=0;}
    if(s.interface_seen)s.intro=360;
    bool active=s.arena&&s.intro<360;
    s.interface_seen=false;s.arena=false;
    return active;
}
} // namespace ssss_hud
