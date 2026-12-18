"""Exercise the generated kernels' control flow using 32 CPU threads per group.

The test substitutes synthetic descriptor lengths, blank visibility masks,
and stubs for raw-address and texture fetches. It does not simulate rasterization.
"""
import re,subprocess,sys,tempfile
from pathlib import Path
from test_hiz import BASE
from prag_hiz import FIRST,SECOND,queue_source,sha
from prag_emit import transform as emit
from direct_vis import transform
from instance_clip import clusters
HEADER=r'''
#include <atomic>
#include <barrier>
#include <algorithm>
#include <cmath>
#include <cstring>
#include <cstdint>
#include <cassert>
#include <thread>
#include <vector>
#include <cstdio>
using uint=uint32_t;
#define constant const
#define device
#define kernel
#define threadgroup
#define atomic_uint uint
#define memory_order_relaxed 0
#define atomic_fetch_add_explicit(p,v,o) __atomic_fetch_add((p),(v),__ATOMIC_RELAXED)
void atomic_fetch_max_explicit(uint*p,uint v,int){
 uint cur=__atomic_load_n(p,__ATOMIC_RELAXED);
 while(cur<v && !__atomic_compare_exchange_n(p,&cur,v,true,__ATOMIC_RELAXED,__ATOMIC_RELAXED)){}
}
template<typename T,typename A> T as_type(A a){static_assert(sizeof(T)==sizeof(A));T b;memcpy(&b,&a,sizeof(b));return b;}
template<class T,class U>T select(T a,U b,bool c){return c?T(b):a;}
int popcount(int a){return __builtin_popcount(uint(a));}
int reverse_bits(int n){uint r=0;for(int i=0;i<32;i++)r=(r<<1)|((uint(n)>>i)&1);return int(r);}
int spvFindUMSB(uint a){return a?31-__builtin_clz(a):-1;}
uint extract_bits(uint x,uint n,uint r){return (x>>n)&((1u<<r)-1);}
int simd_active_threads_mask(){return 1;}
struct dm_loop_state{};
bool dm_lg_go(uint& n,dm_loop_state&,uint){assert(++n<262144);return true;}
template<class T,class U>auto min(T a,U b){return a<b?a:b;}
template<class T,class U>auto max(T a,U b){return a>b?a:b;}
namespace precise{using ::min;using ::max;}
using std::isnan;
using std::isfinite;
using std::abs;
struct float2{float2(float,float=0){}};
struct float4{float x,y,z,w;float operator[](int i){assert(i>=0&&i<4);return 0;}};
struct uint4{uint x,y,z,w;};
struct F{float4 _m0[4096];} f;
struct U{uint4 _m0[48];} u;
struct W{uint _m0[5000];} jobs,entries;
struct spvDescriptorSetBuffer0{
 F *cp_c1=&f,*cp_c3=&f,*cp_c4=&f,*cp_c5=&f,*cp_c6=&f,*cp_c24=&f;
 U *cp_c25=&u,*cp_c27=&u;
 W *cp_s0=&jobs,*cp_s1=&entries,*cp_s2=&entries,*cp_s3=&entries,*cp_s4=&entries,*cp_s5=&entries,*cp_s6=&entries,*cp_s7=&entries,*cp_s8=&entries;
} desc;
#define dm_bs(...) float4{}
#define _121(...) 0
#define _125(...) 0
#define _126(...) 0
#define _127(...) 0
#define _129(...) 0
#define _130(...) 0
#define dmsh_raw_base(...) 0
static uint lens[]={0,1,2,31,32,33,65,127,128,129,511,512,513,1023,1024,1025,4097,16385};
struct Group{std::barrier<> meet{32};uint ticket=0;};
#define threadgroup_barrier(...) group.meet.arrive_and_wait()
static uint seen[64][16400];
static uint h[64+4096];
'''
END=r'''
int main(){
 uint trials=0;
 for(uint n:{0u,1u,6u,17u,18u}){
   std::fill(h,h+64+4096,0);h[0]=1;
   std::memset(seen,0,sizeof seen);jobs=W{};
   f._m0[0].x=as_type<float>(uint(8));u._m0[0].y=128;u._m0[0].w=128;
   u._m0[1].y=256;u._m0[4].y=256;
   jobs._m0[SECOND_PHASE?7:1]=n;
   jobs._m0[5]=n*15+1;
   dm_loop_state state;
   Group groups[3];std::vector<std::thread> workers;
   for(int g=0;g<3;g++)for(uint lane=0;lane<32;lane++)
      workers.emplace_back([&,g,lane](){main0(groups[g],lane,h,desc,lane,state);});
   for(auto&t:workers)t.join();
   assert(h[23]==n && h[24]==n && h[25]==n && h[30]==0 && h[31]==3);
   assert(h[35]==n*(n-1)/2);
   if(SECOND_PHASE)assert(h[32]==n*15+1 && h[33]==h[32]);
   uint want=0;
   for(uint i=0;i<n;i++){
      want+=lens[i];
      for(uint j=0;j<16400;j++){assert(seen[i][j]==uint(j<lens[i]));trials++;}
   }
   assert(h[26]==want && h[27]==want);
 }
 printf("phase %d, %u index checks passed\n",SECOND_PHASE+1,trials);
}
'''

def run(source):
    for k in (FIRST,SECOND):
        meta=dict(source_sha256=BASE[k],original_source_sha256=sha(source/(k+'.metal')),
                  reflection_sha256=sha(source/(k+'.json')))
        s=transform(k,emit(k,queue_source(k,source,meta)))
        s=clusters(k,s)
        code=s[s.index('static inline float prag47_rcp' if k==FIRST else 'kernel void main0('):]
        code=re.sub(r'\[\[.*?\]\]','',code).replace('void main0(','void main0(Group& group,')
        code=code.replace('threadgroup uint prag_next;', 'uint& prag_next=group.ticket;')
        size,idx=(4247,4319) if k==FIRST else (7401,7473)
        code,n=re.subn(r'uint _'+str(size)+r' = _\d+;',f'uint _{size} = lens[prag_object];',code)
        assert n==1
        anchor=f'int _{idx} = _{idx-4};'
        assert code.count(anchor)==1
        code=code.replace(anchor,anchor+f' __atomic_fetch_add(&seen[prag_object][_{idx}],1u,__ATOMIC_RELAXED);')
        with tempfile.TemporaryDirectory() as tmp:
            cc=Path(tmp)/'probe.cpp'
            cc.write_text(HEADER+code+END.replace('SECOND_PHASE',str(int(k==SECOND))))
            subprocess.run(['g++','-std=c++20','-O1','-fwrapv','-pthread','-fsanitize=undefined',
                            '-fno-sanitize-recover=all',str(cc),'-o',str(cc.with_suffix(''))],check=True)
            subprocess.run([str(cc.with_suffix(''))],check=True,timeout=60)

if __name__=='__main__':
    run(Path(sys.argv[1]))
