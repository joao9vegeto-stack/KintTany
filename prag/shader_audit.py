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


def apply_verified(audit,app,work):
    # Source hash and reflection hash are from the previously audited RE Engine
    # Requiem kernel; a matching name alone is NOT sufficient.
    key="9cbd1ee02dae9f36"
    expected_msl="7e27f90dd46c1df0080365a64450b2c92eb091d94c2d663a8cc3af138a1a866a"
    expected_ref="6854f4469e3d913d5322ee2d75c50f4307dd79a3572bebe7a3cc9a5c5c26cda0"
    srcs=list(audit.rglob(key+".mac.metal")); refs=list(audit.rglob(key+".ios.reflection.json"))
    if not srcs or not refs:raise RuntimeError("Targeted source missing from original caches")
    if len({sha(p) for p in srcs})!=1 or len({sha(p) for p in refs})!=1:raise RuntimeError("Conflicting shader variants")
    src,ref=srcs[0],refs[0]
    if sha(src)!=expected_msl or sha(ref)!=expected_ref:
        print("Shared kernel source differs from Requiem; no override applied. Original retained.",flush=True)
        return {}
    obj=json.loads(ref.read_text())
    if (obj.get("chain"),obj.get("key"),obj.get("stage"))!=("7752ec7001b4",key+"_b","cs"):raise RuntimeError("Targeted shader ABI mismatch")
    selftest()
    edited=transform(key,src.read_text())
    msl=work/(key+"_b.metal");msl.write_text(edited)
    air=work/(key+".air")
    rel="msl/b-7752ec7001b4/"+key+"_b.metallib"
    lib=app/rel;lib.parent.mkdir(parents=True,exist_ok=True)
    if lib.exists():raise RuntimeError("Unexpected existing override")
    subprocess.run(["xcrun","-sdk","iphoneos","metal","-c","-O1","-mios-version-min=18.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(msl),"-o",str(air)],check=True)
    subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
    with lib.open("rb") as f:
        if f.read(4)!=b"MTLB":raise RuntimeError("Invalid Metal output")
    return {rel:{"sha256":sha(lib),"source_sha256":sha(msl),"original_source_sha256":sha(src),"reflection_sha256":sha(ref),"reflection_unchanged":True}}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",type=Path);p.add_argument("out",type=Path);p.add_argument("index",type=int)
    a=p.parse_args();inspect(a.source,a.out,a.index)
