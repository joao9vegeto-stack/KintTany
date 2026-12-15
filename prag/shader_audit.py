#!/usr/bin/env python3
"""Read-only investigation of the original distributed shader CAS."""
import argparse, hashlib, io, json, re, sqlite3
from pathlib import Path
import zstandard as zstd

KEYS={"251426e9d44fd558":13,"12a52b683eec95c1":12,"8c48c7ffd257c63d":None,"9cbd1ee02dae9f36":None,"782e8acb3b830c9c":None,"5318516d206dba46":None,"3c5dde027a045df7":None,"1b16be7a9ee2c490":None}
def sha(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def read(db,name):
    r=db.execute("SELECT b.hash,b.codec,b.payload FROM entry e JOIN blob b ON b.id=e.blob WHERE e.name=?",(name,)).fetchone()
    if r is None: return None
    h,codec,payload=r
    if codec==0: data=bytes(payload)
    elif codec==1:
        with zstd.ZstdDecompressor().stream_reader(io.BytesIO(payload)) as f: data=f.read()
    else: raise RuntimeError("Unknown codec")
    if hashlib.blake2b(data,digest_size=16).digest()!=h: raise RuntimeError("CAS blob integrity mismatch: "+name)
    return data

def inspect(folder,out,index):
    m=json.loads((folder/"manifest.json").read_text())
    h=json.loads((Path(__file__).parent/"handoff.json").read_text())
    identity={k:h[k] for k in ("title_id","engine_pin","patch_id","source_sha256","work","romfs")}
    if m["identity"]!=identity or m["shard"]["index"]!=index or m["shard"]["count"]!=4:
        raise RuntimeError("Wrong source identity")
    if not re.fullmatch(r"cas-[a-f0-9]{12}\.db",m["file"]): raise RuntimeError("Unexpected cache file")
    p=folder/m["file"]
    if sha(p)!=m["sha256"]: raise RuntimeError("Shard SHA256 mismatch")
    out.mkdir(parents=True,exist_ok=True)
    report={"shard":index,"chain_db":p.name,"source_run_id":49495491902,"kernels":{}}
    with sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        for key,site in KEYS.items():
            meta=read(db,f"index/{key}.json")
            if meta is None: continue
            meta=json.loads(meta)
            digest=meta["digest"]
            if not re.fullmatch(r"[a-f0-9]{64}",digest): raise RuntimeError("Bad index digest")
            prefix=f"shader/{digest}/"
            names=[x[0] for x in db.execute("SELECT name FROM entry WHERE name>=? AND name<?",(prefix,prefix+"\U0010ffff"))]
            info={"digest":digest,"entries":names,"target_loop_site":site,"variants":{}}
            for label in ("mac","ios"):
                reflection=read(db,f"{prefix}{label}/{key}_b.json")
                msl=read(db,f"{prefix}{label}/{key}_b.metal")
                v={}
                if reflection is not None:
                    obj=json.loads(reflection)
                    (out/f"{key}.{label}.reflection.json").write_bytes(reflection)
                    v["loop_sites"]=obj.get("loop_sites",[])
                    v["reflection_fields"]=list(obj)
                if msl is not None:
                    source=msl.decode("utf-8")
                    lines=source.splitlines()
                    (out/f"{key}.{label}.metal").write_bytes(msl)
                    sites=[]
                    for n,line in enumerate(lines):
                        if re.search(r"dm_loop_site\s+"+str(site)+r"\s*:",line) if site is not None else "dm_loop_site" in line:
                            sites.append({"line":n+1,"context":lines[max(0,n-8):n+9]})
                    v["target_loop_context"]=sites
                    v["source_lines"]=len(lines)
                    v["simd_ballot_rewrite_calls"]=len(re.findall(r"\bdm_mwa_ballot\s*\(",source))
                    v["atomic_calls"]=len(re.findall(r"\batomic_[A-Za-z0-9_]+\s*\(",source))
                    v["barrier_calls"]=len(re.findall(r"\b(?:threadgroup_barrier|simdgroup_barrier)\s*\(",source))
                info["variants"][label]=v
            report["kernels"][key]=info
            print("KERNEL",key,"site",site,"variants",json.dumps(info["variants"],ensure_ascii=False)[:22000],flush=True)
    (out/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("Shard",index,"matched",len(report["kernels"]),"of",len(KEYS),"requested kernels",flush=True)

import subprocess,random,os
def replace_once(s,old,new):
    if s.count(old)!=1: raise RuntimeError("Source anchor mismatch: "+old)
    return s.replace(old,new,1)

def guard(base,count):
    return f"""
    // Requiem: original byte-index arithmetic must not wrap. The host's
    // c27 table stores words before the binding and words in its backing buffer.
    ulong rq_before = ulong((*spvDescriptorSet0.cp_c27)._m0[0].z);
    ulong rq_total = ulong((*spvDescriptorSet0.cp_c27)._m0[0].w);
    if (rq_total <= rq_before) return;
    ulong rq_end = min((rq_total-rq_before)*4ul, 0x100000000ul);
    ulong rq_first = (ulong(as_type<uint>({base}))+4ul) & ~3ul;
    if (rq_first >= rq_end) return;
    ulong rq_capacity = 1ul + (rq_end-1ul-rq_first)/20ul;
    {count} = as_type<float>(uint(min(ulong(as_type<uint>({count})), rq_capacity)));
"""

def transform(key,s):
    if key=="ddbe985b7b252a16":
        anchor="    int _49 = as_type<int>(_46) + as_type<int>((*spvDescriptorSet0.cp_c24)._m0[0].x);"
        s=replace_once(s,anchor,"""    ulong rq_group = ulong(gl_WorkGroupID.x)+ulong(as_type<uint>((*spvDescriptorSet0.cp_c24)._m0[0].x));
    ulong rq_in_before=ulong((*spvDescriptorSet0.cp_c27)._m0[0].x);
    ulong rq_in_total=ulong((*spvDescriptorSet0.cp_c27)._m0[0].y);
    if (rq_in_total <= rq_in_before || rq_group*4ul+2ul >= rq_in_total-rq_in_before || rq_group*16ul+8ul > 0xfffffffful) return;
"""+anchor)
        anchor="    int _70 = -as_type<int>(_60);"
        s=replace_once(s,anchor,guard("_68","_56")+"    if (gl_LocalInvocationID.x >= as_type<uint>(_56)) return;\n"+anchor)
    elif key=="9cbd1ee02dae9f36":
        anchor="    int _64 = _62 * 12;"
        s=replace_once(s,anchor,"""    ulong rq_record=ulong(gl_WorkGroupID.x)*64ul+ulong(gl_LocalInvocationID.x)+ulong(uint(_56));
    ulong rq_in_before=ulong((*spvDescriptorSet0.cp_c27)._m0[0].x);
    ulong rq_in_total=ulong((*spvDescriptorSet0.cp_c27)._m0[0].y);
    if (rq_in_total <= rq_in_before || rq_record*3ul+2ul >= rq_in_total-rq_in_before || rq_record*12ul+8ul > 0xfffffffful) return;
"""+anchor)
        anchor="    int _76 = as_type<int>(_74) * 20;"
        s=replace_once(s,anchor,"""    // Match the guest's existing full-record range rejection without u32 wrap.
    ulong rq_count=ulong(as_type<uint>(_74));
    ulong rq_base=ulong(as_type<uint>(_70));
    ulong rq_guest_limit=ulong(as_type<uint>((*spvDescriptorSet0.cp_c24)._m0[16].z));
    if (!rq_count || rq_base >= rq_guest_limit || rq_base+4ul+(rq_count-1ul)*20ul >= rq_guest_limit) return;
"""+guard("_70","_74")+anchor)
    else: raise RuntimeError("Unexpected shader")
    return s

def selftest():
    # For valid, nonwrapping ranges, clipping removes only stores the original
    # per-store length check would have dropped. It does not invent a loop cap.
    rng=random.Random(20261212)
    for _ in range(10000):
        base=rng.randrange(0,2048); count=rng.randrange(0,3000)
        before=rng.randrange(0,512); total=before+rng.randrange(0,16000)
        first=(base+4)&~3; end=(total-before)*4
        cap=0 if first>=end else 1+(end-1-first)//20
        clipped=min(count,cap)
        assert [i for i in range(count) if before+(first+20*i)//4<total]==list(range(clipped))
        # Exact original unrolled writes for the first kernel (one lane).
        lane=rng.randrange(256); actual=[]; n=lane
        while count-n>768: actual.extend(n+j*256 for j in range(4));n+=1024
        if count-n>256: actual.extend([n,n+256]);n+=512
        if n<count: actual.append(n)
        assert actual==list(range(lane,count,256))
    assert 4+(0xffffffff-1)*20>0xffffffff
    print("10,000 randomized range/unroll cases passed",flush=True)


# Exact source/reflection hashes independently read from Run 4 audit artifact.
TARGETS={
 "251426e9d44fd558":("b10e7bf80dc12bd78c6d1ade5e5d29c45464203229217f7e4cb27c9f682ef227","bb2d2bfec5d6b8f3b108ad4d52f419112fbf0a68a47afdc97f5118d109b150c0",32),
 "12a52b683eec95c1":("dd999d745ed15f9bd1acbe8459ef5502727afe4a0dcdebfa07326f8ba2bfec07","382b8b6e176c8aaa6697c7636162e93b5625fe3077331bef4bf7f067c3ef4c50",32),
 "9cbd1ee02dae9f36":("7e27f90dd46c1df0080365a64450b2c92eb091d94c2d663a8cc3af138a1a866a","1e44982038b3f95bd7adc32741a020b1793ad083607d69330a00617fcfc4369e",64),
}
def persistent_transform(key,s):
    if key not in ("251426e9d44fd558","12a52b683eec95c1"):raise RuntimeError("Wrong persistent kernel")
    # Original source has two atomic OR-zero poll reads and two fixed active-counter
    # updates. Metal 4.0 permits relaxed atomics on this target. Read-only polling
    # avoids modifying the counter cache line; retain the guest's original device
    # fences and active-counter updates exactly. No new memory-order guarantee.
    poll=r'atomic_fetch_or_explicit\((\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s1\)\._m0\[\s*_\d+ \? (?:512|513) : 0\]), 0u, memory_order_relaxed\)'
    s,n=re.subn(poll,r'dm_prag_queue_poll(\1)',s)
    counter=r'(atomic_fetch_add_explicit\(\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s1\)\._m0\[_\d+ \? 513 : 0\], uint\(_\d+\), )memory_order_relaxed\)'
    m=len(re.findall(counter,s))
    if (n,m)!=(2,2):raise RuntimeError("Unexpected persistent queue instruction counts")
    s=replace_once(s,"using namespace metal;\n","using namespace metal;\n\n// Keep the poll out of the large inlined culling kernel; see upstream dm_lg_read_abort.\nstatic __attribute__((noinline)) uint dm_prag_queue_poll(device atomic_uint* p) {\n    return atomic_load_explicit(p, memory_order_relaxed);\n}\n")
    if re.search(r'\bmemory_order_(?:acquire|release|acq_rel)\b',s):raise RuntimeError("Unsupported Metal 4.0 memory order")
    if re.search(r'\b(threadgroup_position_in_grid|threadgroups_per_grid|thread_position_in_grid)\b',s):
        raise RuntimeError("Kernel unexpectedly depends on workgroup index")
    return s

def one(audit,name):
    p=list(audit.rglob(name))
    if not p or len({sha(x) for x in p})!=1:raise RuntimeError("Missing/conflicting original "+name)
    return p[0]

def apply_verified(audit,app,work):
    selftest()
    overrides={}
    for key,(source_hash,ref_hash,threads) in TARGETS.items():
        src=one(audit,key+".mac.metal");ref=one(audit,key+".ios.reflection.json")
        mac=one(audit,key+".mac.reflection.json")
        if sha(src)!=source_hash or sha(ref)!=ref_hash:raise RuntimeError("Original PRAGMATA shader identity mismatch "+key)
        obj=json.loads(ref.read_text());macobj=json.loads(mac.read_text())
        if (obj["chain"],obj["key"],obj["stage"],obj["threadgroup_size"])!=("7752ec7001b4",key+"_b","cs",[threads,1,1]):raise RuntimeError("Shader ABI mismatch")
        for field in ("key","stage","chain","bindings","threadgroup_size","entry","loop_sites","c1","drv_reads"):
            if obj[field]!=macobj[field]:raise RuntimeError("MSL and iOS ABI differ: "+key+" "+field)
        original=src.read_text()
        if threads==32:
            if obj["drv_reads"]:raise RuntimeError("Unexpected dispatch dimension read")
            edited=persistent_transform(key,original)
        else:
            edited=transform(key,original)
        if edited==original:raise RuntimeError("No shader correction "+key)
        msl=work/(key+"_b.metal");msl.write_text(edited)
        air=work/(key+".air")
        rel="msl/b-7752ec7001b4/"+key+"_b.metallib"
        lib=app/rel;lib.parent.mkdir(parents=True,exist_ok=True)
        if lib.exists():raise RuntimeError("Unexpected existing override")
        subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(msl),"-o",str(air)],check=True)
        subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
        with lib.open("rb") as f:
            if f.read(4)!=b"MTLB":raise RuntimeError("Invalid Metal output")
        overrides[rel]={"sha256":sha(lib),"source_sha256":sha(msl),"original_source_sha256":sha(src),"reflection_sha256":sha(ref),"reflection_unchanged":True,"change":"relaxed read-only poll; original device fences and counter writes retained" if threads==32 else "64-bit input/output range checks"}
        print("PRAG verified override:",key,overrides[rel],flush=True)
    if len(overrides)!=3:raise RuntimeError("Expected exactly three changed libraries")
    return overrides
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",type=Path);p.add_argument("out",type=Path);p.add_argument("index",type=int)
    a=p.parse_args();inspect(a.source,a.out,a.index)
