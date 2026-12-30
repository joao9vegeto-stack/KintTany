"""Offline checks of deterministic source-size batching and content keys."""
from aot_batch import partition,object_key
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
