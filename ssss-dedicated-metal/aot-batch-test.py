"""Offline checks of deterministic source-size batching and content keys."""
from aot_batch import partition,object_key,source,PREFIX,reuse_plan
p=[(i,"x"*(1+(i%7)*1000)) for i in range(200)]
groups=partition(p,{10,20,30},max_items=8,max_bytes=10000)
assert [a for g in groups for a,_ in g][:3]==[10,20,30]
assert sorted(a for g in groups for a,_ in g)==list(range(200))
assert all(len(g)<=8 and (len(g)==1 or sum(len(s.encode()) for _,s in g)<=10000) for g in groups)
assert partition(list(reversed(p)),{10,20,30},8,10000)==groups
assert object_key("abi",groups[0])==object_key("abi",groups[0])
assert object_key("abi",groups[0])!=object_key("other",groups[0])
assert object_key("abi",[(1,"x")])!=object_key("abi",[(1,"y")])
print("SSSS_AOT_BATCH_TEST_OK deterministic grouping, full coverage, content identity")

# Verify legacy successful object keys remain byte-identical.
import hashlib
old=[(10,"void L_0000000A(CPU*c){c->eax=1;}")]
legacy=(PREFIX+old[0][1]).encode()
assert source(old,"header-a")==legacy
assert object_key("abi",old,"header-a")==hashlib.sha256(b"abi\0"+legacy).hexdigest()
for helper in ("ssss_rdtsc","ssss_cpuid","ssss_pushad","ssss_popad"):
    body=[(11,"void L_0000000B(CPU*c){"+helper+"(c);}")]
    assert b'#include "ssss_cpu_query.h"' in source(body,"header-a")
    assert object_key("abi",body,"header-a")!=object_key("abi",body,"header-b")
g=[(i,str(i)) for i in range(8)]
saved={tuple(range(4)),(4,5),(6,)}
plan,found=reuse_plan(g,lambda b:tuple(a for a,_ in b) in saved)
assert found and [[a for a,_ in b] for b in plan]==[[0,1,2,3],[4,5],[6],[7]]
assert reuse_plan(g,lambda b:False)==([g],False)
print("SSSS_AOT_LEGACY_CACHE_AND_HELPER_TEST_OK")
