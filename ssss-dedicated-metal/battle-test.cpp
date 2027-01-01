#include <cassert>
#include <cstdio>
#include <unordered_map>
#include <vector>
#include "intro-audio.h"
struct ComObj{unsigned id=0,kind=1,rmask=0x35545844,width=256,height=256,caps=0;std::vector<uint8_t> blob;};
static ComObj grid;
constexpr int K_D3D9TEXTURE=1;
static ComObj* com_get(unsigned n){return n==grid.id?&grid:nullptr;}
static uint8_t* resource_bytes(ComObj*p){return p->blob.data();}
struct HostD9Draw {
    uint64_t vs_key=0xb8fdd0223c4fd49dull,ps_key=0xfffd2936117f9729ull;
    unsigned primitive=5,primitive_count=2,index_buffer=0,start=0,base_vertex=0;
    struct {unsigned offset=0,stride=28,buffer=0;} stream[1];
    unsigned sampler_texture[1]{},inline_bytes=112;
    const uint8_t *inline_vertices=nullptr,*inline_indices=nullptr;
};
#include "battle-hud.inc"
#include "guest-sort.h"
#include <random>
static void test_hud(){
    using namespace ssss_hud;
    grid.id=100;
    uint8_t q[112]{},before[112];
    HostD9Draw d;d.inline_vertices=q;d.sampler_texture[0]=100;
    auto put=[&](int i,float value){memcpy(q+i,&value,4);};
    put(28,128);put(60,128);put(48,.75f);put(80,.75f);
    memcpy(before,q,112);
    state().arena=true;assert(end());
    state().arena=true;observe(d);assert(!end());
    assert(!memcmp(before,q,112)&&d.sampler_texture[0]==100&&d.inline_vertices==q);
    std::mt19937 rng(19);
    for(unsigned n=2;n<=2048;n+=7){
        using Pair=std::pair<uint32_t,uint32_t>;
        std::vector<Pair> ref;
        std::vector<uint8_t> buf(n*8),tmp(n*8);
        for(unsigned j=0;j<n;++j){
            uint32_t k=(rng()%9)*0x30000000u;
            ref.emplace_back(k,j);
            memcpy(buf.data()+8*j,&j,4);memcpy(buf.data()+8*j+4,&k,4);
        }
        std::sort(ref.begin(),ref.end());
        ssss_sort(buf.data(),tmp.data(),n);
        assert(buf==tmp);
        for(unsigned j=0;j<n;++j){
            uint32_t id;memcpy(&id,buf.data()+8*j,4);
            assert(ref[j].second==id&&ref[j].first==ssss_key(buf.data()+8*j));
        }
    }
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
