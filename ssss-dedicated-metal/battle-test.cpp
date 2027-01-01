#include <cassert>
#include <cstdio>
#include <unordered_map>
#include <vector>
#include "intro-audio.h"
struct ComObj{unsigned id=0,kind=1,rmask=0x35545844,width=2048,height=1024,caps=0;std::vector<uint8_t> blob;};
static ComObj grid;
constexpr int K_D3D9TEXTURE=1;
static ComObj* com_get(unsigned n){return n==grid.id?&grid:nullptr;}
static uint8_t* resource_bytes(ComObj*p){return p->blob.data();}
static void com_addref(ComObj*){}
static void gpu_sync(ComObj*){}
struct HostD9Draw {
    uint64_t vs_key=0xb8fdd0223c4fd49dull,ps_key=0xfffd2936117f9729ull;
    unsigned primitive=5,primitive_count=2,index_buffer=0,start=0,base_vertex=0;
    struct {unsigned offset=0,stride=28,buffer=0;} stream[1];
    unsigned sampler_texture[1]{},inline_bytes=112;
    const uint8_t *inline_vertices=nullptr,*inline_indices=nullptr;
};
#include "battle-hud.inc"
static void test_hud(){
    using namespace ssss_hud;
    grid.id=8181;
    observe(&grid,nullptr,0);assert(hash(nullptr,0)==14695981039346656037ull);
    state().grid=grid.id;
    uint8_t quad[112]{},tmp[112]{};
    HostD9Draw d;d.inline_vertices=quad;
    for(int side=0;side<2;side++){
        d.sampler_texture[0]=70+side;state().hashes[70+side]=name[side];
        put(quad,side?801.f:224.f);put(quad+48,.375f);
        put(quad+24,side?240.f/2048.f:0.f);put(quad+80,get(quad+24)+60.f/2048.f);
        fix(d,tmp);
    }
    end();assert(state().previous==3);
    for(int side=0;side<2;side++){
        for(int i=0;i<4;++i){
            auto p=quad+28*i;
            put(p,(side?1029.f:121.f)+(i&1)*128.f);
            put(p+4,1.f+(i>>1)*128.f);
            put(p+20,(i&1)*.75f);put(p+24,(i>>1)*.75f);
        }
        d.inline_vertices=quad;d.sampler_texture[0]=90+side;
        state().hashes[90+side]=face[1-side];fix(d,tmp);assert(d.inline_vertices==quad);
        state().hashes[90+side]=face[side];fix(d,tmp);
        assert(d.inline_vertices==tmp&&d.sampler_texture[0]==grid.id);
        assert(get(tmp+20)==(side?253.f:1.f)/2048.f&&get(tmp+24)==(side?64.f:1.f)/1024.f);
        assert(get(quad+20)==0.f&&get(quad+24)==0.f);
    }
    end();assert(state().previous==0);
}
int main(){
    test_hud();
    using namespace ssss_intro;
    Clock c;
    uint64_t now=1000000000ull;
    for(int i=0;i<20;i++)c.tick(true,now+=66666667);
    assert(std::abs(c.rate-.25f)<.001f);
    c.tick(false,now+=66666667);assert(c.rate==1);
    for(int i=0;i<20;i++)c.tick(true,now+=16666667);
    assert(c.rate==1);
    for(float tempo:{.25f,.5f,.75f,1.f}){
        Stretch fx;int n=0,cross=0;float last=0;
        for(int i=0;i<375;i++){
            float l[512]{},r[512]{};
            const unsigned expected=fx.required(512,tempo);
            const unsigned consumed=fx.mix(l,r,512,tempo,[&](float*a,float*b,int k){
                for(int j=0;j<k;j++,n++)a[j]=b[j]=float(std::sin(n*440.*6.283185307179586/48000.));
            });
            assert(consumed==expected);
            for(int j=0;j<512;j++){
                assert(l[j]==r[j]&&std::abs(l[j])<=1.0001f);
                if(l[j]>0&&last<=0)++cross;
                last=l[j];
            }
        }
        assert(std::abs(cross-1760)<10);
        assert(std::abs(n-192000*tempo)<1400);
        printf("tempo %.2f source %d output 192000 pitch %.2f Hz\n",tempo,n,cross/4.);
    }
    puts("SSSS_BATTLE_RUNTIME_TEST_OK");
}
