from __future__ import annotations
import hashlib,json,re,subprocess,os
from pathlib import Path
from shader_audit import one,sha,replace_once
KEY="8c48c7ffd257c63d"
SOURCE="420386c747f07af980bda5959a9eba05b9930a0578c47a7d2b40f8b9d2c59cfc"
REF="0b0e13e4a4b0e02e39f4951143e23096c2c59bc526ccd8702558da69a3e6844e"
MACREF="5ea9b0e4f24bfff22f8c01a9da447abd578afd3b26c4819170ca6e9a602692c4"
REL="msl/b-7752ec7001b4/"+KEY+"_b.metallib"
def transform(s):
    if re.search(r'\b(threadgroup_position_in_grid|threadgroups_per_grid|thread_position_in_grid)\b',s):raise RuntimeError("grid-dependent shader")
    poll=r'atomic_fetch_or_explicit\((\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s7\)\._m0\[\s*_\d+ \? (?:512|513) : 0\]), 0u, memory_order_relaxed\)'
    counter=r'(atomic_fetch_add_explicit\(\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s7\)\._m0\[_\d+ \? 513 : 0\], uint\(_\d+\), )memory_order_relaxed\)'
    edited,n=re.subn(poll,r'dm_prag_queue_poll(\1)',s)
    if n!=2 or len(re.findall(counter,s))!=2 or len(re.findall(counter,edited))!=2:raise RuntimeError("Unexpected queue layout")
    edited=replace_once(edited,"using namespace metal;\n","using namespace metal;\nstatic __attribute__((noinline)) uint dm_prag_queue_poll(device atomic_uint* p) { return atomic_load_explicit(p, memory_order_relaxed); }\n")
    for marker,count in (("dm_loop_site",19),("atomic_thread_fence(",1)):
        if s.count(marker)!=count or edited.count(marker)!=count:raise RuntimeError("Changed fences/loop guards")
    if re.search(r'\bmemory_order_(?:acquire|release|acq_rel)\b',edited):raise RuntimeError("Unsupported ordering")
    return edited
def build(audit,app,work):
    src=one(audit,KEY+".mac.metal");ref=one(audit,KEY+".ios.reflection.json");mac=one(audit,KEY+".mac.reflection.json")
    if (sha(src),sha(ref),sha(mac))!=(SOURCE,REF,MACREF):raise RuntimeError("Shader source identity")
    a=json.loads(ref.read_text());b=json.loads(mac.read_text())
    for k in ("key","stage","chain","bindings","threadgroup_size","entry","loop_sites","c1","drv_reads"):
        if a[k]!=b[k]:raise RuntimeError("ABI mismatch "+k)
    if (a["key"],a["stage"],a["chain"],a["threadgroup_size"],a["drv_reads"])!=(KEY+"_b","cs","7752ec7001b4",[32,1,1],{}):raise RuntimeError("Unexpected ABI")
    if len(a["loop_sites"])!=19 or a["loop_sites"][-1]["site"]!=19:raise RuntimeError("Unexpected loop sites")
    s=src.read_text();edited=transform(s)
    work.mkdir(parents=True,exist_ok=True);msl=work/(KEY+"_b.metal");msl.write_text(edited)
    air=work/(KEY+".air");dest=app/REL;dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():raise RuntimeError("Existing override")
    subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(msl),"-o",str(air)],check=True)
    subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(dest)],check=True)
    with dest.open("rb") as f:
        if f.read(4)!=b"MTLB":raise RuntimeError("Invalid output")
    result={REL:{"sha256":sha(dest),"source_sha256":sha(msl),"original_source_sha256":SOURCE,"reflection_sha256":REF,"reflection_unchanged":True,"change":"third persistent queue: two relaxed non-writing polls; both active counter updates and 19 loop guards retained"}}
    print("Verified third persistent queue override:",json.dumps(result),flush=True)
    return result
if __name__=="__main__":
    p=Path(os.environ["RUNNER_TEMP"]);out=p/"prag-run9-preflight";out.mkdir(exist_ok=True)
    result=build(p/"prag-audit",out/"app",out/"work")
    (out/"overrides.json").write_text(json.dumps(result,indent=2)+"\n")
