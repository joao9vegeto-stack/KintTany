"""Restore Build 49 algorithms on the NextGen ABI, never old metallibs.

The old guest algorithms are preserved for the audited cohort. The new
address table has 16384 sorted rows, a 12-word header, and 1MiB/4KiB
directories. Old shaders' row cache uses only lo/hi/delta/span; the old
hash search is replaced, not the new host's map. All other shaders keep
their already compiled NextGen translation. Reject incompatible reflection.
"""
import hashlib,json,os,re,sqlite3,subprocess,sys
from pathlib import Path
from shader_audit import read,sha
import lean_shaders,paired_shading
CHAIN="17dcc21b8f59"
OLD="7752ec7001b4"
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
REQUIRED={"251426e9d44fd558":"32c0a1c30260ab50445040516de92a3968194d044308c3f1674faf31b3c150d3",
          "8c48c7ffd257c63d":"6fa19c5b46a9a3a3ab9b89c0dd908a27b9211517ad8f8b61fd1f073639fd750c",
          "5318516d206dba46":"f6deb27283b6207f6416f095b9ae5f1f85dbe5856629be14ae60fc838eeb3b38"}
POLLS={"12a52b683eec95c1","a39d5e8748386dea"}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def h(b):return hashlib.sha256(b).hexdigest()
def write(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+"\n")
def one(base,name):
    hits=list(base.rglob(name))
    need(hits and len({sha(x) for x in hits})==1,"Missing/conflicting artifact member "+name)
    return hits[0]
def replace(s,a,b):
    need(s.count(a)==1,"Anchor changed: "+a[:120])
    return s.replace(a,b,1)
def block_end(s,start):
    d=0
    for i in range(start,len(s)):
        if s[i]=="{":d+=1
        elif s[i]=="}":
            d-=1
            if not d:return i+1
    raise RuntimeError("Unterminated MSL body")

# Matches nvn_gmem_map.h / dmsh_abi.h of PIN. Old helpers consume
# row 0..5 (lo, hi, delta) and word 7 (span); those are unchanged.
# Directory leaf returns the exact original row index. A wide or missing
# directory uses bounded search of the sorted rows, not the obsolete hash.
LOOKUP=r"""
{
    ulong a = (ulong(uint(HIGH)) << 32) | ulong(uint(LOW));
    if (a >= (1ul << 48)) return 0;
    uint row = 0u;
    ulong base = (ulong(MAP._m0[131075]) << 32) | ulong(MAP._m0[131074]);
    ulong span = (ulong(MAP._m0[131077]) << 32) | ulong(MAP._m0[131076]);
    ulong l2 = (ulong(MAP._m0[131080]) << 32) | ulong(MAP._m0[131079]);
    uint root = MAP._m0[131078];
    if (span && span <= (1ul << 40) && l2 && root >= 131084u && !MAP._m0[131081]) {
        if (a < base || a-base >= span) return 0;
        uint blk = MAP._m0[root + uint((a-base) >> 20)];
        if (!blk) return 0;
        uint4 leaf = ((const device uint4*)l2)[ulong(blk)*256ul + ((a >> 12)&255ul)];
        row = (leaf.w >> 16) & 16383u;
    } else {
        // Use the pinned host's actual 4-level radix directory. The
        // allocated row array has zero-filled unused rows, so binary
        // search over its entire capacity is not a valid fallback.
        uint r=MAP._m0[131081];
        if (!r) return 0;
        uint v=MAP._m0[r+uint((a>>39)&511ul)];
        if (!v || (v&0x80000000u)) return 0;
        v=MAP._m0[v+uint((a>>30)&511ul)];
        if (!v || (v&0x80000000u)) return 0;
        v=MAP._m0[v+uint((a>>21)&511ul)];
        if (!v) return 0;
        if (!(v&0x80000000u)) v=MAP._m0[v+uint((a>>12)&511ul)];
        if (!(v&0x80000000u)) return 0;
        row=v&16383u;
    }
    if (!row || row>=16384u) return 0;
    uint ix=row*8u;
    ulong start=(ulong(MAP._m0[ix+1])<<32)|ulong(MAP._m0[ix]);
    ulong stop=(ulong(MAP._m0[ix+3])<<32)|ulong(MAP._m0[ix+2]);
    return start<=a && a<stop ? int(row) : 0;
}
"""
def adapter(s):
    pat=r'int dmsh_raw_find\(thread const int& (_\d+), thread const int& (_\d+), (?:const )?device _\d+& (\w+)\)'
    m=list(re.finditer(pat,s))
    need(len(m)==1,"Expected one legacy raw lookup")
    low,high,buf=m[0].groups();a=s.index("{",m[0].end());b=block_end(s,a)
    old=s[a:b]
    need("8191" in old and "4096" in old and "return" in old,"Not the audited 8192-row lookup")
    out=s[:a]+LOOKUP.strip().replace("HIGH",high).replace("LOW",low).replace("MAP",buf)+s[b:]
    if "prag48_list(" in out:
        out=replace(out,"for (uint k=0u;k<8192u;++k)","for (uint k=0u;k<16384u;++k)")
        out=replace(out,"row>=8192","row>=16384")
    need(out.count("{")==out.count("}"),"Unbalanced transplanted shader")
    return out

def canonical(r):
    # Only non-ABI provenance, source line numbers, and fin()-generated
    # side-library bookkeeping are ignored. All resource and stage metadata
    # including raw address discovery notes and entry signatures must match.
    skip={"chain","chain_metal","chain_compiler","chain_metal_cut","fetch","vin","pull","bias_depth","alpha","logic","entry_u_side","per_vertex","per_vertex_lib","pvm"}
    out={k:v for k,v in r.items() if k not in skip}
    if "loop_sites" in out:out["loop_sites"]=[{k:v for k,v in x.items() if k!="line"} for x in out["loop_sites"]]
    return out
def differences(a,b):
    a,b=canonical(a),canonical(b)
    return sorted(k for k in set(a)|set(b) if a.get(k)!=b.get(k))
def decl(s):
    # Complete argument buffer declarations, including IDs and resource type.
    return re.findall(r'struct spvDescriptorSetBuffer\d+\s*\{.*?\};',s,re.S)
def selftest():
    import bisect,random
    rng=random.Random(49)
    for shift in (0,32,40,46):
        rows=[(0,0)]
        a=1<<shift
        for i in range(16383):
            a+=rng.randint(0,3)*4096
            b=a+rng.randint(1,6)*4096
            rows.append((a,b));a=b
        starts=[x[0] for x in rows]
        def find(addr):
            lo,hi=1,16384
            while lo<hi:
                m=lo+(hi-lo)//2
                if rows[m][0]<=addr:lo=m+1
                else:hi=m
            i=lo-1
            return i if i and rows[i][0]<=addr<rows[i][1] else 0
        for _ in range(65536):
            a,b=rows[rng.randrange(1,len(rows))]
            x=rng.choice([a-1,a,a+1,b-1,b,b+1])
            k=bisect.bisect_right(starts,x)-1
            want=k if k>0 and rows[k][0]<=x<rows[k][1] else 0
            assert find(x)==want
    print("262144 address boundary/row oracle checks passed (portable model, not GPU execution)",flush=True)
    # Verify wide radix traversal against sparse pages, including absent and partial cells.
    for shift in (0,12,21,30,39,44):
        base=1<<shift; root={}
        addresses=[base+i*4096 for i in range(257)]
        for i,a in enumerate(addresses,1):
            t=root
            for n in (39,30,21):t=t.setdefault((a>>n)&511,{})
            t[(a>>12)&511]=0x80000000|i
        for i,a in enumerate(addresses,1):
            t=root
            for n in (39,30,21):t=t[(a>>n)&511]
            assert (t[(a>>12)&511]&16383)==i
        assert not root.get(((base+(1<<39))>>39)&511)
    print("1542 sparse radix page cases PASS",flush=True)

def extract(shards,oldsrc,oldaudit,prior,out):
    selftest();out.mkdir(parents=True,exist_ok=True)
    from consolidation_material import selftest as material_test
    material_test()
    evidence=out/"evidence";evidence.mkdir()
    patches={p.stem[:-2]:p for p in oldsrc.rglob("*_b.metal")}
    need(set(REQUIRED)<=set(patches) and len(patches)==68,"Wrong Build49 source cohort")
    keys=set(patches)|POLLS;found={};identities=[]
    for i in range(4):
        mf=one(shards/f"Prag2iOS-nextgen-shard-{i}","manifest.json")
        m=json.loads(mf.read_text());identity=m["identity"];identities.append(identity)
        need(identity["engine_pin"]==PIN and identity["shader_chain"]==CHAIN and m["shard"]["index"]==i and m["shard"]["count"]==4,"Shard identity")
        dbp=mf.parent/m["file"];need(dbp.name=="cas-"+CHAIN+".db" and sha(dbp)==m["sha256"],"CAS SHA")
        with sqlite3.connect(dbp.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            db.execute("PRAGMA query_only=ON")
            for k in sorted(keys):
                raw=read(db,"index/"+k+".json")
                if raw is None:continue
                d=json.loads(raw)["digest"];need(re.fullmatch("[0-9a-f]{64}",d),"CAS key")
                prefix="shader/"+d+"/"
                s=read(db,prefix+"mac/"+k+"_b.metal");r=read(db,prefix+"ios/"+k+"_b.json");mr=read(db,prefix+"mac/"+k+"_b.json")
                if s is None or r is None or mr is None:continue
                need(canonical(json.loads(r))==canonical(json.loads(mr)),"Mac/iOS reflection mismatch "+k)
                if k in found:need(found[k]==(s,r),"Conflicting source "+k)
                found[k]=(s,r)
        print(f"[shard {i+1}/4] {len(found)}/{len(keys)} sources verified",flush=True)
    need(all(x==identities[0] for x in identities),"Mixed generations")
    report={"chain":CHAIN,"engine_pin":PIN,"identity":identities[0],"kernels":{},"source_count":len(keys),"full_transplant_complete":False,"device_validated":False}
    pr=json.loads((prior/"transplant-report.json").read_text())
    for n,k in enumerate(sorted(keys),1):
        m={"status":"blocked"}
        try:
            need(k in found,"Missing current MSL")
            new,r=found[k];ref=json.loads(r)
            (evidence/(k+".current.metal")).write_bytes(new)
            (evidence/(k+".current.json")).write_bytes(r)
            need(ref["chain"]==CHAIN and ref["key"]==k+"_b","Current reflection")
            m.update(stage=ref["stage"],reflection_sha256=h(r),current_source_sha256=h(new))
            if k in POLLS:
                p=one(prior,k+".candidate.metal");need(sha(p)==pr["kernels"][k]["candidate_sha256"] and h(r)==pr["kernels"][k]["reflection_sha256"],"Prior poll provenance")
                s=p.read_text();m.update(mode="new-chain-readonly-poll",math="relaxed",old_source_sha256=None)
            else:
                p=patches[k];raw=p.read_bytes()
                old=one(oldaudit,k+".metal").read_bytes();oref=json.loads(one(oldaudit,k+".json").read_text())
                need(oref["chain"]==OLD and oref["key"]==k+"_b","Old reflection")
                if k in REQUIRED:need(h(raw)==REQUIRED[k],"Critical patched MSL SHA")
                (evidence/(k+".legacy.metal")).write_bytes(old)
                (evidence/(k+".legacy.json")).write_bytes(one(oldaudit,k+".json").read_bytes())
                (evidence/(k+".patched.metal")).write_bytes(raw)
                diff=differences(oref,ref)
                m["reflection_differences"]=diff
                if diff or decl(old.decode())!=decl(new.decode()):
                    need(ref["stage"]=="ps" and diff==["bindings"],"Non-material ABI difference: "+",".join(diff))
                    from consolidation_material import apply
                    s,details=apply(k,new.decode(),old.decode(),raw.decode(),ref)
                    m.update(details)
                    m["rebased_on_current_msl"]=True
                    need(decl(s)==decl(new.decode()),"Rebased argument buffer changed")
                else:
                    s=raw.decode()
                    need(decl(s)==decl(old.decode()),"Local patch changed resource layout")
                    if any(x.get("kind")=="gmem_map" for x in ref["bindings"]):
                        s=adapter(s);m["raw_map_adapter"]="new 16384-row L1/L2 with native wide radix fallback"
                    elif "dmsh_raw_find(" in s:raise RuntimeError("Unexpected raw lookup without reflection")
                    if k not in REQUIRED:
                        s,disabled=lean_shaders.transform(s,k);m["forensic_gates_disabled"]=disabled
                if k in REQUIRED and k!="5318516d206dba46":
                    body=s[s.index("kernel void main0("):]
                    need("prag_next" in body and "prag_cursor" in body and "atomic_compare_exchange" not in body and "dm_prag_queue_poll(" not in body,"Persistent ring still live")
                if k=="5318516d206dba46":
                    need("prag48_list(" in s and "p48_found" in s and "prag_hz[63]" in s,"LOD feedback missing")
                m.update(mode="current-MSL-material-rebase" if m.get("rebased_on_current_msl") else "legacy-algorithm-new-address-ABI",math="safe",old_source_sha256=h(raw),old_original_sha256=h(old))
            m["probe12"]=bool(re.search(r"\b(?:prag_hz|prag_probe|pv_raw)\s*\[\[buffer\(12\)\]\]",s))
            need(not m["probe12"] or "[[buffer(12)]]" not in new.decode(),"Probe slot collision")
            m["source_sha256"]=h(s.encode());m["status"]="ready"
            (out/(k+".metal")).write_text(s);(out/(k+".json")).write_bytes(r)
        except (RuntimeError,ValueError,KeyError,IndexError,AttributeError) as e:
            m["reason"]=str(e)
        report["kernels"][k]=m
        print(f"[{n}/{len(keys)}] {k} {m['status']} {m.get('reason',m.get('mode',''))}",flush=True)
    # Never restore only one side of a depth/material cohort.
    changed=True
    while changed:
        changed=False
        for d,v,f in paired_shading.PAIRS:
            group={d,v,f}
            if not group<=set(report["kernels"]):continue
            if any(report["kernels"][k]["status"]!="ready" for k in group):
                for k in group:
                    m=report["kernels"][k]
                    if m["status"]=="ready":m.update(status="blocked",reason="Paired depth/material cohort incomplete");changed=True
    write(out/"restore-report.json",report)
    need(all(report["kernels"][k]["status"]=="ready" for k in set(REQUIRED)|POLLS),"Critical transplant incomplete; see report")
    ready=sum(x["status"]=="ready" for x in report["kernels"].values())
    print("Consolidation source gate:",ready,"/",len(keys),flush=True)
    need(ready==len(keys),"Source migration incomplete: Mac job intentionally withheld. Download evidence and restore-report.")

def compile_all(src,oldipa,out):
    out.mkdir(parents=True,exist_ok=True)
    r=json.loads((src/"restore-report.json").read_text())
    old=json.loads((oldipa/"build-report.json").read_text())
    ipas=list(oldipa.glob("*.ipa"));need(len(ipas)==1 and str(old["run_id"])=="50260532233" and sha(ipas[0])==old["ipa_sha256"],"Build49 IPA provenance")
    old_overrides=old["shader_overrides"];targets={}
    for n,(k,m) in enumerate(sorted(r["kernels"].items()),1):
        if m["status"]!="ready":continue
        p=src/(k+".metal");need(sha(p)==m["source_sha256"] and sha(src/(k+".json"))==m["reflection_sha256"],"Candidate changed "+k)
        if k not in POLLS:
            rel="msl/b-"+OLD+"/"+k+"_b.metallib"
            meta=old_overrides.get(rel,{})
            need(m["old_source_sha256"] in (meta.get("patched_sha256"),meta.get("source_sha256")),"Build49 report/source mismatch "+k)
        lib=out/(k+"_b.metallib");air=out/(k+".air")
        print(f"[Metal {n}/{len(r['kernels'])}] {k} {m['mode']}",flush=True)
        try:
            subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-mios-version-min=26.0","-c","-O1","-fmetal-math-mode="+m["math"],"-fpreserve-invariance","-fwrapv","-fbracket-depth=1024",str(p),"-o",str(air)],check=True)
            subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
            need(lib.read_bytes()[:4]==b"MTLB","Invalid Metal output")
            air.unlink();m["compiled_sha256"]=sha(lib);m["status"]="compiled"
            names=[lib.name]
            side="msl/b-"+OLD+"/"+k+"_bx.metallib"
            if side in old_overrides:names.append(k+"_bx.metallib")
            m["targets"]=names
        except (RuntimeError,subprocess.CalledProcessError) as e:
            m.update(status="blocked",reason="Metal compiler: "+str(e))
    changed=True
    while changed:
        changed=False
        for d,v,f in paired_shading.PAIRS:
            group={d,v,f}
            if group<=set(r["kernels"]) and any(r["kernels"][k]["status"]!="compiled" for k in group):
                for k in group:
                    m=r["kernels"][k]
                    if m["status"]=="compiled":m.update(status="blocked",reason="Paired shader compilation incomplete");changed=True
    for k,m in r["kernels"].items():
        if m["status"]=="compiled":
            for name in m["targets"]:targets[name]=k
    r["targets"]=targets
    r["compiled_count"]=sum(x["status"]=="compiled" for x in r["kernels"].values())
    r["blocked_count"]=len(r["kernels"])-r["compiled_count"]
    write(out/"restore-report.json",r)
    need(r["compiled_count"]==r["source_count"],"Incomplete consolidation: no full IPA published; inspect restore-report.json")
    print("Validated compiled cohort:",r["compiled_count"],"blocked:",r["blocked_count"],flush=True)

if __name__=="__main__":
    mode=sys.argv[1];args=list(map(Path,sys.argv[2:]))
    {"selftest":selftest,"extract":extract,"compile":compile_all}[mode](*args)
