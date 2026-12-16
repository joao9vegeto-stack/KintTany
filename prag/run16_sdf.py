"""Verified SDF variant from Run 15 CAS audit; no guest binary changes."""
from __future__ import annotations
import hashlib,json,re,subprocess
from pathlib import Path
KEY="a39d5e8748386dea"
CHAIN="7752ec7001b4"
SRC="6dc001f383534ea5b723521183fc7603494b48321d88986f1991aab0681c07af"
REF="d7b08d3054cc5cba117b9138f0bcb58259de68621c92397cf518ddb35cae2a34"
REL="msl/b-"+CHAIN+"/"+KEY+"_b.metallib"
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def transform(s):
    old = r'atomic_fetch_or_explicit\((\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s1\)\._m0\[_\d+ \? (512|513) : 0\]), 0u, memory_order_relaxed\)'
    matches=list(re.finditer(old,s))
    if [m.group(2) for m in matches]!=["512","513"]: raise RuntimeError("Wrong SDF poll pair")
    edited,n=re.subn(old,r'atomic_load_explicit(\1, memory_order_relaxed)',s)
    if n!=2: raise RuntimeError("Wrong count")
    for marker,count in (("dm_loop_site",11),("atomic_thread_fence(",2),("atomic_fetch_add_explicit(",s.count("atomic_fetch_add_explicit(")),("atomic_compare_exchange_weak_explicit(",s.count("atomic_compare_exchange_weak_explicit("))):
        if s.count(marker)!=count or edited.count(marker)!=count: raise RuntimeError("Unexpected SDF control flow")
    if 'dm_lg_go(dm_lg, dm_loop, 10u)' not in edited: raise RuntimeError("Site 10 lost")
    return edited
def build(audit,app,work):
    src=audit/(KEY+".metal");ref=audit/(KEY+".json")
    if (digest(src),digest(ref))!=(SRC,REF): raise RuntimeError("Run 15 verified source identity mismatch")
    r=json.loads(ref.read_text())
    if (r["key"],r["chain"],r["stage"],r["entry"],r["threadgroup_size"])!=(KEY+"_b",CHAIN,"cs","main0",[32,1,1]): raise RuntimeError("Shader ABI")
    if len(r["loop_sites"])!=11 or r["loop_sites"][9]["site"]!=10 or r["loop_sites"][9]["barrier"]: raise RuntimeError("Unexpected loop layout")
    if not any(x.get("msl_name")=="cp_s1" and x.get("rw") for x in r["bindings"]): raise RuntimeError("Queue storage layout")
    work.mkdir(parents=True,exist_ok=True);msl=work/(KEY+"_b.metal");msl.write_text(transform(src.read_text()))
    air=work/(KEY+".air");dest=app/REL;dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists(): raise RuntimeError("Existing override")
    subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(msl),"-o",str(air)],check=True)
    subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(dest)],check=True)
    with dest.open("rb") as f:
        if f.read(4)!=b"MTLB": raise RuntimeError("Bad Metal output")
    meta={"sha256":digest(dest),"source_sha256":digest(msl),"original_source_sha256":SRC,"reflection_sha256":REF,"reflection_unchanged":True,"change":"SDF variant 20: two non-writing atomic counter polls; no queue dimensions, atomic updates, fences or loop guard changes"}
    print("Verified SDF override:",json.dumps(meta),flush=True)
    return {REL:meta}
