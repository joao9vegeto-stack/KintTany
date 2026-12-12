#!/usr/bin/env python3
"""Read-only investigation of the original distributed shader CAS."""
import argparse, hashlib, io, json, re, sqlite3
from pathlib import Path
import zstandard as zstd

KEYS={
 "cc1baed32a8ed2e1":13, "0d9d7953d2910767":10,
 "a9e2acadae148742":1, "f0fccfe78c982eda":19,
 "ddbe985b7b252a16":None, "553260b1942d12f3":None,
 "782e8acb3b830c9c":None, "9cbd1ee02dae9f36":None,
}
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
    report={"shard":index,"chain_db":p.name,"source_run_id":48952577267,"kernels":{}}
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

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source",type=Path);p.add_argument("out",type=Path);p.add_argument("index",type=int)
    a=p.parse_args();inspect(a.source,a.out,a.index)
