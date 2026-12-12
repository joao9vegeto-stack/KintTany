"""Partition full shader keys and merge only native content-addressed cache entries."""
import hashlib, json, os, re, sqlite3, sys
from pathlib import Path

def assign_keys(keys,pairs,count):
    keys=sorted(set(keys))
    if count<2 or len(keys)<count:raise ValueError("Invalid shard count")
    parent={k:k for k in keys}
    def root(k):
        while parent[k]!=k:
            parent[k]=parent[parent[k]]
            k=parent[k]
        return k
    for a,b in pairs:
        if a in parent and b in parent:
            x,y=root(a),root(b)
            if x!=y:parent[max(x,y)]=min(x,y)
    comp={}
    for k in keys:comp.setdefault(root(k),[]).append(k)
    target=(len(keys)+count-1)//count
    # Keep related pixel/vertex shaders together when practical; split only
    # oversized connected components. Upstream expands remaining dependencies.
    blocks=[]
    for group in comp.values():
        if len(group)>target:
            stride=max(1,target//4)
            blocks.extend(group[i:i+stride] for i in range(0,len(group),stride))
        else:blocks.append(group)
    groups=[[] for _ in range(count)]
    for block in sorted(blocks,key=lambda b:(-len(b),b[0])):
        i=min(range(count),key=lambda i:(len(groups[i]),i))
        groups[i].extend(block)
    assert sorted(k for group in groups for k in group)==keys
    assert all(groups)
    return [sorted(g) for g in groups]

def digest(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def valid_db(path):
    if not re.fullmatch(r"cas-[a-f0-9]+\.db",path.name):raise RuntimeError("Unexpected cache database "+path.name)
    with sqlite3.connect("file:"+str(path)+"?mode=ro",uri=True) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise RuntimeError("Invalid CAS "+path.name)
        n=db.execute("SELECT count(*) FROM entry WHERE name LIKE 'index/%'").fetchone()[0]
        if n<=0:raise RuntimeError("No shader index entries "+path.name)
        return n

def export_shard(work,dst,identity):
    marker=json.loads((work/"shard-complete.json").read_text())
    cache=work/"shader/cache"
    databases=list(cache.glob("cas-*.db"))
    if len(databases)!=1:raise RuntimeError("Expected exactly one native CAS")
    source=databases[0]
    with sqlite3.connect(source,timeout=60) as db:
        result=db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if result and result[0]:raise RuntimeError("Could not checkpoint shard WAL")
    entries=valid_db(source)
    dst.mkdir(parents=True,exist_ok=True)
    target=dst/source.name
    source.replace(target)
    data={"identity":identity,"shard":marker,"file":target.name,"sha256":digest(target),"entries":entries}
    (dst/"manifest.json").write_text(json.dumps(data,indent=2))
    print("Verified shard cache:",marker,"index entries:",entries,"bytes:",target.stat().st_size,flush=True)

def merge_shards(engine,work,source,identity,expected,count):
    from contextlib import closing
    sys.path.insert(0,str(engine/"dm/tools"))
    import shader_cache
    manifests=sorted(source.glob("*/manifest.json"))
    if len(manifests)!=count:raise RuntimeError("Missing distributed cache artifacts")
    sources=[]
    indexes=set()
    names=set()
    assigned=0
    for p in manifests:
        m=json.loads(p.read_text())
        marker=m["shard"]
        if m["identity"]!=identity or marker["count"]!=count or marker["index"] in indexes:
            raise RuntimeError("Incompatible or duplicate shard "+str(p))
        indexes.add(marker["index"]);assigned+=marker["keys"]
        path=p.parent/m["file"]
        if path.parent!=p.parent or digest(path)!=m["sha256"] or valid_db(path)!=m["entries"]:
            raise RuntimeError("Shard integrity mismatch "+str(p))
        names.add(path.name);sources.append(path)
    if indexes!=set(range(count)) or assigned!=expected or len(names)!=1:
        raise RuntimeError("Incomplete distributed assignment")
    cache=work/"shader/cache";cache.mkdir(parents=True,exist_ok=True)
    dest=cache/next(iter(names))
    store=shader_cache.Store(dest)
    try:
        for path in sources:
            for prefix in ("shader/","index/","metallib/ios/"):
                print("Merge",path.parent.name,prefix,store.take(path,prefix),flush=True)
            if store.full or store.resets:raise RuntimeError("Merged cache failed")
            path.unlink()
    finally:store.close()
    coverage=valid_db(dest)
    if coverage<expected*0.90:raise RuntimeError(f"Insufficient native cache coverage {coverage}/{expected}; refusing expensive duplicate build")
    print(f"Distributed cache merged: {coverage}/{expected} index entries",flush=True)

if __name__=="__main__":
    keys=[f"{i:016x}" for i in range(100)]
    pairs=[(keys[i],keys[i+1]) for i in range(0,40,2)]
    groups=assign_keys(keys,pairs,4)
    assert len(groups)==4 and sum(map(len,groups))==100
    assert max(map(len,groups))<=30
    print("Shard partition self-test passed:",list(map(len,groups)))
