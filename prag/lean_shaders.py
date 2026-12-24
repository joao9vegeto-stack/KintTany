"""Disable forensic-only gates in Build 49 MSL; leave instance residency intact."""
import hashlib,re,sys
from pathlib import Path
import prag_visibility as vis, paired_shading as pair, instance_clip, visibility_id as vid
def digest(b):return hashlib.sha256(b).hexdigest()
def transform(s,k):
    if k==instance_clip.KEY:return s,0
    if k not in (set(vis.EXPECTED)|set(vis.OTHER)|pair.FRAGMENT|{vid.MATERIAL_Z,pair.AUDIT_VS}):return s,0
    if "prag_hz" in s:raise ValueError("unexpected residency probe "+k)
    if re.search(r"(?:prag_probe|pv_raw)\s*\[\s*0\s*\]\s*(?:[+\-*/]?=(?!=)|\+\+|--)",s):raise ValueError("probe header mutated "+k)
    out,n=re.subn(r"\bprag_probe\[0\]","0u",s)
    if k==pair.AUDIT_VS:
        out,c=re.subn(r"\bpv_raw\[0\]","0u",out)
        out,d=re.subn(r"pv_vid < pv_raw\[29\]","false",out)
        if c!=2 or d!=2:raise ValueError("raw vertex audit changed")
        n+=c+d
    if not n:raise ValueError("missing forensic gates "+k)
    return out,n
def apply(engine,source,work,app,old):
    sys.path.insert(0,str(engine/"dm/ios/tools"))
    import ios_metal
    keys=(set(vis.EXPECTED)|set(vis.OTHER)|pair.FRAGMENT|{vid.MATERIAL_Z,pair.AUDIT_VS})-{instance_clip.KEY}
    results={};stage=work/"lean-shaders";stage.mkdir()
    for i,k in enumerate(sorted(keys),1):
        rel="msl/b-"+vis.CHAIN+"/"+k+"_b.metallib"
        meta=old.get(rel)
        if not meta:raise ValueError("No Build 49 provenance "+rel)
        hits=list(source.rglob(k+"_b.metal"))
        if len(hits)!=1:raise ValueError("Expected one verified source "+k)
        raw=hits[0].read_bytes()
        if digest(raw)!=meta["patched_sha256"]:raise ValueError("Build 49 MSL digest mismatch "+k)
        s,n=transform(raw.decode(),k)
        p=stage/(k+"_b.metal");p.write_text(s)
        lib=stage/(k+"_b.metallib")
        if k in pair.VERTEX or k in vis.EXPECTED or k in pair.UV_MIX or k in (vid.OPAQUE,vis.ALPHA,vis.MAT,vid.MATERIAL_Z,vis.VIS):
            pair.compile_vertex(ios_metal,p,lib)
        else:ios_metal.compile(str(p),str(p.with_suffix(".air")),str(lib))
        data=lib.read_bytes()
        if data[:4]!=b"MTLB":raise ValueError("invalid metallib "+k)
        for target in [rel,rel.replace("_b.metallib","_bx.metallib")]:
            if target not in old:continue
            if digest((app/target).read_bytes())!=old[target]["sha256"]:raise ValueError("old library mismatch "+target)
            if old[target]["patched_sha256"]!=digest(raw):raise ValueError("typed source mismatch "+target)
            (app/target).write_bytes(data)
            results[target]={**old[target],"baseline_sha256":old[target]["sha256"],"sha256":digest(data),"size":len(data),"patched_sha256":digest(p.read_bytes()),"forensic_gates_disabled":n}
        print(f"[lean shader {i}/{len(keys)}] {k}: {n} trace gates disabled",flush=True)
    return results
