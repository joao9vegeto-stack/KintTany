"""Run against the original batch audit directory, with C++17 on the host."""
from pathlib import Path
import re, subprocess, sys, tempfile
from test_hiz import BASE
from prag_emit import FIRST, SITES, MASK_ITER, transform
from prag_hiz import queue_source, sha
from prag_visibility import EXPECTED, OTHER, instrument
import visibility_id as vid

HEADER = r"""
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>
using uint=uint32_t;
using atomic_uint=uint;
#define device
#define memory_order_relaxed 0
uint atomic_fetch_add_explicit(uint *p,uint v,int){uint old=*p; *p+=v; return old;}
template<typename T,typename A> T as_type(A a){static_assert(sizeof(T)==sizeof(A));T b;memcpy(&b,&a,sizeof(b));return b;}
int popcount(int a){return __builtin_popcount(uint(a));}
int reverse_bits(int n){uint r=0;for(int i=0;i<32;i++)r=(r<<1)|((uint(n)>>i)&1);return int(r);}
int spvFindUMSB(uint a){return a?31-__builtin_clz(a):-1;}
template<typename... A>int _129(A...){assert(false);return 0;}
template<typename... A>int _130(A...){assert(false);return 0;}
uint simd_active_threads_mask(){return 1;}
struct U {uint x,y,z,w;};
struct Bank {U _m0[8];};
struct Buffer {uint _m0[128];};
Bank bounds,base;
Buffer out;
struct {Bank *cp_c27=&bounds, *cp_c1=&base;Buffer *cp_s0=&out;} spvDescriptorSet0;
uint prag_hz[64]={1};
int main(){
base._m0[0].x=8;
int trials=0;
"""

def verify_site(key,s,site):
    first,_,_,last,bucket=site
    a=s.index(f'uint _{first} = (1u <<')
    b=s.index(';',s.index(f'int _{last} = ',a))+1
    code=s[a:b]
    decl=set(re.findall(r'\b(?:int|float|bool|uint) (_\d+)\b',code))
    extern=set(re.findall(r'\b_\d+\b',code))-decl-{'_129','_130'}
    lower='_134' if key==FIRST else '_139'
    assert lower in extern
    init=' '.join('int '+v+' = 0;' for v in sorted(extern-{lower}))
    rank=re.findall(r'int (_\d+) = popcount\(_\d+\);',code)[-1]
    counter=([29,28,12,20,5] if key==FIRST else [29,28,16,24])[bucket]
    return f"""
    for(uint gl_SubgroupInvocationID=0;gl_SubgroupInvocationID<32;gl_SubgroupInvocationID++){{
      for(uint valid=0;valid<2;valid++){{
       bounds._m0[0].y=valid?128:0;
       uint start=211+gl_SubgroupInvocationID;
       out._m0[{counter}]=start;
       uint hits=prag_hz[{12+bucket}],misses=prag_hz[17];
       float {lower}=as_type<float>((1u<<gl_SubgroupInvocationID)-1u);
       {init}
       {code}
       assert({rank}==0 && uint(_{last})==(valid?start:0u));
       assert(out._m0[{counter}]==start+valid);
       assert(prag_hz[{12+bucket}]==hits+valid && prag_hz[17]==misses+1-valid);
       trials++;
      }}
    }}
    """

def verify_stride(key,s):
    gate,nxt,idx,end,selector,valid,step,site=MASK_ITER[key]
    a=s.index(f'if (_{gate})\n                    {{\n                        if (prag_hz')
    b=s.index('// KK_WORKAROUND_9',a)
    code=s[a:b]+'}'
    return f"""
    for(uint n=1;n<=257;n++)for(uint mask=0;mask<8;mask++){{
        for (uint lane=0;lane<std::min(32u,n);lane++){{
            uint _{end}=n; int _{nxt}=int(lane);
            uint seen=0,expected=0,steps=0;
            for (uint j=lane; j<n; j+=32) if ((j/32)%3!=mask%3)expected++;
            bool prag_past_mask=false;
            do {{
               int _{idx}=_{nxt};
               bool prag_mask_valid=true;
               bool _{gate}=(_{idx}/32)%3==mask%3;
               float _{selector}=as_type<float>(13u);
               {code}
               ++seen;
               _{nxt}=_{idx}+32;
               if (uint(_{nxt})>=n)break;
            }}while(++steps<10);
            assert(seen==expected && steps<10);
            trials++;
        }}
    }}
    """

def test(source):
    code=HEADER
    for key,digest in BASE.items():
        old=dict(source_sha256=digest,original_source_sha256=sha(source/(key+'.metal')),
                 reflection_sha256=sha(source/(key+'.json')))
        base=queue_source(key,source,old)
        edited=transform(key,base)
        for site in SITES[key]:
            code+=verify_site(key,edited,site)
        code+=verify_stride(key,edited)
    with tempfile.TemporaryDirectory() as d:
        exe=Path(d)/'visibility44'
        subprocess.run(['c++','-std=c++17','-fwrapv','-O1','-x','c++','-','-o',str(exe)],
                       input=code+'printf("%d cases passed\\n",trials);}',text=True,check=True)
        subprocess.run([str(exe)],check=True)
    for key in EXPECTED|OTHER:
        s,info=instrument(key,(source/(key+'.metal')).read_bytes(),(source/(key+'.json')).read_bytes())
        assert s.count('{')==s.count('}')
        if key in vid.MESH:
            assert s.count('p.prag44_id =')==2 and s.count('dm_stage_body(prag44_cluster,')==2
        if key==vid.ALPHA:
            assert 'prag44_uint(' in s and 'r.m_93_ui.x = gl_PrimitiveID' in s
    opaque=source/(vid.OPAQUE+'.metal')
    if opaque.exists():
        assert 'prag44_uint(' in vid.typed(opaque.read_text(),vid.OPAQUE)
    for cluster in (0,1,127,128,8192,0x1ffffff):
        for n in range(126):
            assert ((cluster<<7)|n)==cluster*128+n
    print('Visibility ABI and 756 packed ID cases passed')

if __name__=='__main__':
    test(Path(sys.argv[1]))
