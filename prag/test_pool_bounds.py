"""Run with two nvn_mtl.m paths after backports, before and after patch_native.
Extract the actual lookup/cache code and stub the Metal handle for a host-only test.
A suffix lookup must never publish a GPU buffer for an earlier segment.
"""
import subprocess as sp
from pathlib import Path
import sys
import tempfile

if len(sys.argv)!=3:
    raise SystemExit("usage: test_pool_bounds.py BEFORE.m AFTER.m")
with tempfile.TemporaryDirectory() as temp:
    for old,src in [(1,sys.argv[1]),(0,sys.argv[2])]:
        s=Path(src).read_text()
        def cut(a,b):
         i=s.index(a);return s[i:s.index(b,i)]
        code='''
       #include <stdint.h>
       #include <stdatomic.h>
       #include <stdio.h>
       #include <assert.h>
       #include <string.h>
       #define MAX(x,y) ((x)>(y)?(x):(y))
       #define MIN(x,y) ((x)<(y)?(x):(y))
       #define MLOG(...) (void)0
       #define MTL_LEN_UNKNOWN UINT64_MAX
       #define NVN_MEMORY_POOL_FLAGS_VIRTUAL 1
       #define t_pc test_table
       #define pool_gen_cur() 1
       ''' +cut('enum { REACH_WHOLE','static pool_ent *g_pools')+'''
       static pool_ent g_pools[2];
       ''' +cut('enum { PC_BITS','static __thread pc_tab')+'''
       static pc_tab test_table;
       '''+cut('static inline unsigned pc_slot(', 'static void pc_put(int i,')+'''
       static void check(uint64_t begin,uint64_t size,int old){
        memset(&test_table,0,sizeof test_table);
        int bi=0;
        uint64_t finish=begin+size;
        uint64_t boundary=(finish-1)&~((1ull<<22)-1);
        assert(begin<boundary && boundary<finish);
        g_pools[bi]=(pool_ent){.lo=boundary,.hi=boundary+(1ull<<22),.base=boundary,.end=boundary+(1ull<<22),.blen=1ull<<22,.flags=1,.gpu=0x230000000};
        uintptr_t lo=0,hi=0,*pc_lo=&lo,*pc_hi=&hi,want_lo=begin,want_hi=finish;
        int reach=0,*pc_reach=&reach,has_buf=1;
        uint64_t addr=finish-64;
       ''' +cut('if (has_buf) {', 'else if (chi == g_pools[bi].hi)')+'''
        pc_put_ex(0,addr,lo,hi,hi,reach);
        const pc_ent *c=pc_get(begin,size);
        printf("guest %llx..%llx tail %llx prefix=%s gap=%llu bytes\\n",(long long)begin,(long long)finish,(long long)boundary,c?"INVALID HIT":"MISS",(long long)(boundary-begin));
        assert(!!c==old);
        assert(pc_get(addr,64));assert(!pc_get(addr,65));assert(!pc_get(addr,UINT64_MAX-1));
        if(!old){
          assert(!pc_get(boundary-1,1));
          assert(!pc_get(addr,MTL_LEN_UNKNOWN));
          pc_ent simulated=test_table.last;simulated.lo=begin;assert(!pc_holds(&simulated,begin,size));
          simulated.blen=8;assert(!pc_holds(&simulated,boundary,9));
          simulated.vbuf_gen=0;assert(pc_holds(&simulated,boundary,8));
        }
       }
       int main(void){check(0xe11bec2c0ull,3268128,OLD);check(0xe0de9c2c0ull,3268128,OLD);check(0xe0dedb680ull,3009120,OLD);}
       '''
        code=code.replace('__unsafe_unretained id<MTLBuffer>', 'void *').replace('OLD',str(old))
        c=Path(temp)/'cache.c'
        exe=Path(temp)/'cache'
        c.write_text(code)
        sp.run(['cc','-O2','-fsanitize=undefined',c,'-o',exe],check=True)
        sp.run([exe],check=True)
