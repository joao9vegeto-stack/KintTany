"""Host-side regression on the exact generated camera kernel, using mock buffers.
Use actual MSL address lookup, split loads and directory validation over host memory.
The fixture supplies the Hi-Z response.
The generated culling, packing, masks, LOD logic and atomic counters execute.
"""
from pathlib import Path
import sys,re,subprocess,tempfile
from instance_clip import KEY,transform
from test_direct_vis import HEADER

CPU=HEADER.split('static uint lens')[0].replace('uint _m0[5000]','uint _m0[65536]').replace('struct float2{float2(float,float=0){}};', '''
struct half2{_Float16 x,y;};
struct float2{float x,y; float2(float a,float b=0):x(a),y(b){} float2(half2 a):x(a.x),y(a.y){}};''').replace(
'#define dmsh_raw_base(...) 0','').replace('#define dm_bs(...) float4{}','')+r"""
using std::isfinite;
using std::abs;
float hiz;
#define dm_bs(...) float4{hiz,0,0,0}
using _36=W;
using ulong=unsigned long;
struct uint2 {uint x,y;};
static_assert(sizeof(ulong)==8);
uint hdr[4096];
W rawmap;
const ulong address=0xdfffff000ul;
void empty_map(){
 memset(&rawmap,0,sizeof rawmap);
 for(uint i=1;i<8192;i++)rawmap._m0[8*i]=rawmap._m0[8*i+1]=~0u;
}
void region(uint k,uint off,uint end){
    ulong a[3]={address+off,address+end,ulong(hdr)-address};
    memcpy(rawmap._m0+8*k,a,sizeof a);
    rawmap._m0[8*k+7]=end-off;
}
static void atomic_fetch_min_explicit(uint *p,uint val,int){
 uint old=__atomic_load_n(p,__ATOMIC_RELAXED);
 while(old>val && !__atomic_compare_exchange_n(p,&old,val,true,__ATOMIC_RELAXED,__ATOMIC_RELAXED)){}
}
static uint trace[4160+223*8];
static W mask,models,feedback,output;
static F camera,frame,options,params;
"""
TEST=r"""
static void prepare(uint n,float left,float right,float z0,float z1,bool record){
 jobs=entries=mask=models=feedback=output=W{};
 camera=frame=options=params=F{};
 u=U{};hiz=0.0f;empty_map();region(1,0,4096);
 memset(trace,0,sizeof trace);trace[0]=record;trace[63]=n;
 memset(hdr,0,sizeof hdr);
 desc.cp_c3=&camera;desc.cp_c4=&frame;desc.cp_c5=&options;desc.cp_c24=&params;
 desc.cp_s1=&mask; desc.cp_s2=&entries; desc.cp_s3=&models;
 desc.cp_s5=&feedback; desc.cp_s6=&output;
 params._m0[0].x=as_type<float>(n);
 params._m0[17].z=as_type<float>(16u);
 u._m0[0]={0,128,0,8};u._m0[1]={0,n*20,0,4};
 u._m0[2]={0,64,0,1};u._m0[3]={0,n,0,0};
 desc.cp_s4=&rawmap;
 models._m0[0]=uint(address);models._m0[1]=uint(address>>32);
 models._m0[2]=4096;feedback._m0[0]=0xffffffffu;
 hdr[0]=as_type<uint>(left);hdr[1]=as_type<uint>(-0.5f);
 hdr[2]=as_type<uint>(z0);hdr[3]=1;
 hdr[4]=as_type<uint>(right);hdr[5]=as_type<uint>(0.5f);
 hdr[6]=as_type<uint>(z1);hdr[7]=1;hdr[8]=128;hdr[32]=62;hdr[512]=4;hdr[768]=3;
 camera._m0[0].x=camera._m0[1].y=camera._m0[2].w=1;
 camera._m0[3].z=0.1f;
 camera._m0[23]={1280,480,0,0};camera._m0[34].z=as_type<float>(257u);
 options._m0[5]={0,0,640,240};
 for(uint i=0;i<n;i++) {
    uint *m=entries._m0+20*i;
    m[0]=m[5]=m[10]=as_type<uint>(1.f);m[15]=257;
    output._m0[i]=0xffffffffu;
 }
}
static void dispatch(uint workers=8){
 dm_loop_state state;std::vector<std::thread> threads;
 for(uint i=0;i<workers;i++) threads.emplace_back([&]{main0(desc,trace,state);});
 for(auto&t:threads)t.join();
}
int main(){
 // The 8 projected endpoints round to the SAME column on each side of W=0.
 // On the clipped face, x/w at w=0.1 actually covers 64..96 px from center.
 for(bool tr:{true,false})for(uint n:{0u,1u,31u,32u,33u,64u,65u,137u,223u}){
    prepare(n,0.01f,0.015f,-32.f,32.f,tr);
    uint want=0;
    for(uint i=0;i<n;i++){
       if(i%9==2) mask._m0[i/32]|=1u<<(i%32);
       else if(i%11==3)entries._m0[20*i+12]=0xffffffffu;
       else if(i%5==1)entries._m0[20*i+15]=1;
       else want++;
    }
    dispatch();
    assert(jobs._m0[1]==want && !jobs._m0[4]);
    assert(!tr || (trace[3]==n && trace[16]==want && trace[12]==want));
    if (want)assert(feedback._m0[0]==0);
    std::sort(output._m0,output._m0+want);
    for(uint i=0,j=0;i<n;i++) if(i%9!=2 && i%11!=3 && i%5!=1)assert(output._m0[j++]==i);
 }
 prepare(64,-1,1,3,4,true);hiz=1;dispatch();
 assert(jobs._m0[1]==64 && !jobs._m0[4] && trace[9]==64);
 prepare(32,-1,1,3,4,true);dispatch();assert(jobs._m0[1]==32 && !trace[9]);
 prepare(7,-1,1,3,4,true);empty_map();dispatch();assert(trace[21]==7 && trace[8]==7 && jobs._m0[1]==0);
 prepare(7,-1,1,3,4,true);hdr[3]=hdr[7]=0;dispatch();assert(trace[22]==7 && trace[8]==7 && jobs._m0[1]==0);
 prepare(71,0.01f,0.015f,-32,32,true);u._m0[3].y=19;dispatch();
 assert(trace[10]==52 && jobs._m0[1]==19 && output._m0[19]==0xffffffffu);
 prepare(7,7,8,2,3,true);camera._m0[25]={-1,0,1,0};dispatch();
 assert(!jobs._m0[1] && trace[14]==7 && !trace[16]);
 prepare(7,0.01f,0.015f,-32,-31,true);camera._m0[25]={0,0,1,0};dispatch();
 assert(!jobs._m0[1] && !trace[16]);
 prepare(13,0.01f,0.015f,-32,32,true);
 hdr[3]=3;hdr[7]=7;hdr[8]=0;hdr[9]=2048;hdr[10]=3072;dispatch();
 assert(trace[18]==13 && !trace[17] && !feedback._m0[0]);
 for(uint i=0;i<13;i++)assert((output._m0[i]>>24)==1);
 prepare(13,0.01f,0.015f,-32,32,true);hdr[3]=515;hdr[7]=7;
 hdr[9]=2048;hdr[10]=3072;dispatch();assert(!trace[18] && !feedback._m0[0]);
 for(uint i=0;i<13;i++)assert((output._m0[i]>>24)==2);
 prepare(64,-1,1,3,4,false);hiz=1;dispatch();assert(jobs._m0[1]==64 && !jobs._m0[4]);
 prepare(64,-1,1,0,4,true);dispatch();assert(jobs._m0[1]==64 && trace[15]==64);
 // Same model, same valid lodMeshletsOffset. Reproduce a count changing
 // from 62 to 0 without changing the header. A coarser list is still live.
 for(bool tr:{true,false})for(uint mode=0;mode<5;mode++){
    prepare(17,0.01f,0.015f,-32,32,tr);
    hdr[3]=2;hdr[7]=3;hdr[8]=4096;hdr[9]=2048;hdr[1024]=62;
    models._m0[2]=12288;
    if(mode!=1)region(2,4096,8192);
    if(mode==2)hdr[1024]=0;
    if(mode==3)hdr[1024]=~0u;
    if(mode==4){hdr[8]=8188;hdr[2047]=62;}
    dispatch();
    assert(jobs._m0[1]==17 && feedback._m0[0]==0);
    assert(!tr || trace[30]==(mode?17u:0u));
    for(uint j=0;j<17;j++){
        uint* r=trace+4160+j*8;
        assert((output._m0[j]>>24)==uint(mode!=0));
        assert(r[0]==(mode==0?1:mode==2?27:mode==3?29:26));
        assert(r[2]==uint(address) && r[3]==uint(address>>32));
        if(mode==4)assert(r[7]==8192);
    }
 }
 // Third entry holds the directory tail across two disjoint GPU ranges.
 prepare(5,0.01f,0.015f,-32,32,true);
 hdr[3]=2;hdr[7]=3;hdr[8]=8188;hdr[9]=2048;hdr[2047]=62;
 models._m0[2]=12288;region(2,4096,8192);region(3,8192,12288);
 dispatch();assert(jobs._m0[1]==5 && !trace[26] && !trace[18]);
 prepare(1,0.01f,0.015f,-32,32,true);models._m0[2]=80;
 dispatch();assert(trace[20]==1 && !jobs._m0[1]);
 prepare(1,0.01f,0.015f,-32,32,true);hdr[7]=3;
 dispatch();assert(trace[25]==1 && !jobs._m0[1]);
 prepare(1,0.01f,0.015f,-32,32,true);hdr[3]=513;
 dispatch();assert(trace[24]==1 && !jobs._m0[1]);
 prepare(1,0.01f,0.015f,-32,32,true);hdr[32]=0;
 dispatch();assert(trace[31]==1 && feedback._m0[0]==0);
 assert(isfinite(prag47_rcp(0.f)));
 // Seven independent separating planes. No rescue behind camera or wholly to one side.
 for(uint i=1;i<1025;i++){
   float w=float(i);
   assert(prag47_out(2*w,0,0,w)&2u);assert(prag47_out(-2*w,0,0,w)&1u);
   assert(prag47_out(0,2*w,0,w)&8u);assert(prag47_out(0,-2*w,0,w)&4u);
   assert(prag47_out(0,0,2*w,w)&32u);assert(prag47_out(0,0,-2*w,w)&16u);
   assert(prag47_out(0,0,0,-w)&64u);assert(!prag47_out(w,-w,0,w));
 }
 printf("instance pass: raw address table, 15 residency cases, grid/mask/depth/bounds, 8192 plane checks passed\n");
}
"""
def run(d):
    p=Path(d)/KEY
    raw=p.with_suffix('.metal').read_bytes()
    refl=p.with_suffix('.json').read_bytes()
    s,_=transform(raw,refl)
    raw=s[s.index('int dmsh_raw_find('):s.index('int _101(')]
    raw=raw[:raw.rindex('static inline __attribute__')]
    s=(raw+s[s.index('static inline float prag47_rcp'):]).replace('thread ','')
    s=re.sub(r'\[\[.*?\]\]','',s)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'inst.cpp'
        path.write_text(CPU+s+TEST)
        subprocess.run(['g++','-std=c++20','-O1','-fwrapv','-pthread','-fsanitize=undefined,float-cast-overflow',
                        '-fno-sanitize-recover=all',str(path),'-o',str(path.with_suffix(''))],check=True)
        subprocess.run([str(path.with_suffix(''))],check=True,timeout=60)

if __name__=='__main__':run(sys.argv[1])
