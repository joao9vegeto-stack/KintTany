"""Source-level port of the old persistent RE Engine culling fixes.

Do not import any old metallib, raw-address table, reflection, or host binary
into chain 17dcc21b8f59. Old MSL is a comparison oracle only. Four read-only
poll fixes can be carried by semantic anchors. The direct-instance scheduler
is carried only if the whole original entry is alpha-equivalent; otherwise
publish the exact sources and differences, not an allegedly fixed IPA.
"""
import argparse, difflib, hashlib, json, re, sqlite3, subprocess
from pathlib import Path
from shader_audit import read, sha, TARGETS, persistent_transform
import run9_shader, run16_sdf, prag_emit, direct_vis, instance_clip

CHAIN="17dcc21b8f59"
OLD="7752ec7001b4"
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
QUEUES={"251426e9d44fd558":("cp_s1",13), "12a52b683eec95c1":("cp_s1",12),
        "8c48c7ffd257c63d":("cp_s7",19), "a39d5e8748386dea":("cp_s1",10)}
DIRECT={direct_vis.FIRST,direct_vis.SECOND}
KEYS=set(QUEUES)|{instance_clip.KEY}
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def digest(b):return hashlib.sha256(b).hexdigest()
def write(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False)+"\n")
def one(base,name):
    p=list(base.rglob(name))
    need(p and len({sha(x) for x in p})==1,"Missing or inconsistent "+name)
    return p[0]
def entry(s):
    a=s.index("kernel void main0(")
    return s[:a],s[a:]
TOKEN=re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|[A-Za-z_]\w*|(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?)[uUlLfF]*|[^\s]')
def tokens(s):
    return [x for x in TOKEN.findall(s) if not x.startswith(("//","/*"))]
def alpha(old,new):
    a,b=tokens(old),tokens(new)
    if len(a)!=len(b):raise ValueError(f"Entry token count differs {len(a)} != {len(b)}")
    names={}; reverse={}
    for i,(x,y) in enumerate(zip(a,b)):
        if re.fullmatch(r"_\d+",x) and re.fullmatch(r"_\d+",y):
            if names.get(x,y)!=y or reverse.get(y,x)!=x:
                raise ValueError(f"Non-bijective SSA at token {i}")
            names[x]=y;reverse[y]=x
        elif x!=y:raise ValueError(f"Entry differs at token {i}: {x} != {y}")
    return names
def end_pair(s,i,left,right):
    need(s[i]==left,"Delimiter start")
    depth=1
    for j in range(i+1,len(s)):
        if s[j]==left:depth+=1
        if s[j]==right:depth-=1
        if not depth:return j+1
    raise ValueError("Unbalanced delimiter")
def strip_probe(s):
    # Remove only purely diagnostic conditional statements. Never delete
    # an else branch or an expression that could affect the gameplay path.
    n=0
    while True:
        found=False
        for m in re.finditer(r"\bif\s*\(",s):
            a=s.index("(",m.start());b=end_pair(s,a,"(",")")
            cond=s[a+1:b-1]
            if "prag_hz[0]" not in cond:continue
            need("||" not in cond and "!prag_hz[0]" not in cond,"Nontrivial probe guard")
            i=b
            while s[i].isspace():i+=1
            if s[i]=="{":j=end_pair(s,i,"{","}")
            else:
                need(not s[i:].startswith("if"),"Nested unbraced probe")
                j=s.index(";",i)+1
            need(not re.match(r"\s*else\b",s[j:]),"Probe owns else branch")
            s=s[:m.start()]+s[j:];n+=1;found=True;break
        if not found:break
    s,c=re.subn(r"device uint\*\s*prag_hz\s*\[\[buffer\(12\)\]\],\s*","",s)
    need(c==1 and n>0 and "prag_hz" not in s,"Probe removal incomplete")
    return s,n

def poll_port(s,key):
    slot,site=QUEUES[key]
    # This is the old shader_audit/run9/run16 correction applied to NEW
    # source: two OR-zero polling operations, never the active-worker writes.
    addr=rf"(\(device\s+atomic_uint\s*\*\)\s*&\(\*spvDescriptorSet0\.{slot}\)\._m0\[\s*_\d+\s*\?\s*(512|513)\s*:\s*0\s*\])"
    pat=rf"atomic_fetch_or_explicit\(\s*{addr}\s*,\s*0u\s*,\s*memory_order_relaxed\s*\)"
    hits=list(re.finditer(pat,s))
    need(sorted(m.group(2) for m in hits)==["512","513"],key+" exact two counter polls not found")
    count=rf"atomic_fetch_add_explicit\(\s*\(device\s+atomic_uint\s*\*\)\s*&\(\*spvDescriptorSet0\.{slot}\)\._m0\[\s*_\d+\s*\?\s*513\s*:\s*0\s*\]"
    need(len(re.findall(count,s))==2,key+" active-worker counter layout differs")
    need(re.search(r"dm_loop_site\s+"+str(site)+r"\s*:",s),key+" loop site not present")
    need("dm_prag_nextgen_poll" not in s and s.count("using namespace metal;")==1,"Poll helper anchor")
    out=re.sub(pat,r"dm_prag_nextgen_poll(\1)",s)
    out=out.replace("using namespace metal;","using namespace metal;\nstatic __attribute__((noinline)) uint dm_prag_nextgen_poll(device atomic_uint* p) { return atomic_load_explicit(p, memory_order_relaxed); }\n",1)
    for marker in ("atomic_fetch_add_explicit(","atomic_compare_exchange_weak_explicit(","atomic_thread_fence(","threadgroup_barrier(","simdgroup_barrier(","dm_loop_site ","dm_lg_go("):
        need(s.count(marker)==out.count(marker),key+" changed "+marker)
    need(out.count("dm_prag_nextgen_poll(")==3,"Poll count")
    need(tokens(entry(out)[1].split("{",1)[0])==tokens(entry(s)[1].split("{",1)[0]),"Entry ABI changed")
    return out

def direct_port(old,new,key):
    # Re-run the *actual* Build 49 transformation on its verified original
    # source. Preserve the new chain's helper prefix, descriptor types, gmem
    # directory, function constants and original entry signature.
    before,body=entry(old)
    newpre,newbody=entry(new)
    mapping=alpha(body,newbody)
    patched=persistent_transform(key,old) if key==direct_vis.FIRST else run9_shader.transform(old)
    patched=direct_vis.transform(key,prag_emit.transform(key,patched))
    patched=instance_clip.clusters(key,patched)
    _,pbody=entry(patched)
    pbody,n=strip_probe(pbody)
    def rename(m):
        x=m.group(0)
        need(x in mapping,"Unmapped old SSA "+x)
        return mapping[x]
    pbody=re.sub(r"\b_\d+\b",rename,pbody)
    signature=pbody.split("{",1)[0]
    signature=re.sub(r"uint prag_lane \[\[thread_index_in_threadgroup\]\],\s*","",signature)
    need(tokens(signature)==tokens(newbody.split("{",1)[0]),"Direct entry ABI differs")
    need(not any(x in pbody for x in ("dm_prag_queue_poll(","atomic_compare_exchange","prag_hz","dm_mwa_ballot(")),"Old persistent ring still live")
    need(pbody.count("prag_next")>=3 and "prag_cursor" in pbody,"No direct traversal")
    out=newpre+(instance_clip.HELPERS+"\n" if key==direct_vis.FIRST else "")+pbody
    return out,{"ssa_mapped":len(mapping),"diagnostic_branches_removed":n,"whole_entry_alpha_equivalent":True}

def selftest():
    assert alpha("uint _1 = _2;","uint _8 = _9;")=={"_1":"_8","_2":"_9"}
    for a,b in [("_1+_1","_2+_3"),("_1+3","_2+4")]:
        try:alpha(a,b)
        except ValueError:pass
        else:raise AssertionError("Unsafe alpha match")
    s="kernel void main0(device uint* prag_hz [[buffer(12)]], uint a) { if (prag_hz[0]) { if (a) { prag_hz[1]=2; } } a++; if (a && prag_hz[0]) prag_hz[2]=3; }"
    p,n=strip_probe(s);assert n==2 and "prag_hz" not in p and "a++" in p
    print("Portable transplant guards passed",flush=True)

def extract(base,old,out):
    selftest()
    out.mkdir(parents=True,exist_ok=True)
    found={};identities=[];indexes=set()
    for i in range(4):
        mf=one(base/f"Prag2iOS-nextgen-shard-{i}","manifest.json")
        m=json.loads(mf.read_text());idn=m["identity"]
        need(idn["engine_pin"]==PIN and idn["shader_chain"]==CHAIN and m["shard"]["index"]==i and m["shard"]["count"]==4,"Wrong shard identity")
        identities.append(idn)
        p=mf.parent/m["file"];need(p.name=="cas-"+CHAIN+".db" and sha(p)==m["sha256"],"CAS digest mismatch")
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            db.execute("PRAGMA query_only=ON")
            for k in sorted(KEYS):
                raw=read(db,"index/"+k+".json")
                if raw is None:continue
                idx=json.loads(raw);d=idx["digest"]
                need(re.fullmatch("[0-9a-f]{64}",d),"Wrong CAS key")
                pref="shader/"+d+"/"
                src=read(db,pref+"mac/"+k+"_b.metal")
                r=read(db,pref+"ios/"+k+"_b.json")
                mr=read(db,pref+"mac/"+k+"_b.json")
                need(src is not None and r is not None and mr is not None,"Missing source/reflection "+k)
                refl,mac=json.loads(r),json.loads(mr)
                for field in ("chain","key","stage","entry","bindings","threadgroup_size","loop_sites","c1","drv_reads"):
                    need(refl.get(field)==mac.get(field),"Mac MSL/iOS ABI differs "+k+" "+field)
                need(refl["chain"]==CHAIN and refl["key"]==k+"_b" and refl["stage"]=="cs" and refl["entry"]=="main0","Wrong new compute ABI "+k)
                need(refl["threadgroup_size"]==([64,1,1] if k==instance_clip.KEY else [32,1,1]),"Unexpected workgroup "+k)
                if k in found:need(found[k]==(src,r),"Conflicting source "+k)
                found[k]=(src,r)
        print(f"[{i+1}/4] Verified shard {i}, located {len(found)}/{len(KEYS)} kernels",flush=True)
    need(all(x==identities[0] for x in identities),"Mixed source generation")
    need(set(found)==KEYS,"Missing requested compute sources")
    report={"engine_pin":PIN,"chain":CHAIN,"old_chain":OLD,"identity":identities[0],"kernels":{},"device_validated":False,"full_transplant_complete":False}
    for k,(raw,r) in sorted(found.items()):
        s=raw.decode();oldsrc=one(old,k+".metal").read_bytes();oldref=one(old,k+".json").read_bytes()
        a,b=json.loads(oldref),json.loads(r)
        need(a["chain"]==OLD and a["key"]==k+"_b","Wrong comparison source")
        if k==instance_clip.KEY:expected=(instance_clip.SOURCE,instance_clip.REF)
        elif k==run9_shader.KEY:expected=(run9_shader.SOURCE,run9_shader.REF)
        elif k==run16_sdf.KEY:expected=(run16_sdf.SRC,run16_sdf.REF)
        else:expected=TARGETS[k][:2]
        need((digest(oldsrc),digest(oldref))==expected,"Original verified source hash differs "+k)
        (out/(k+".original.metal")).write_bytes(raw);(out/(k+".reflection.json")).write_bytes(r)
        (out/(k+".build49-original.metal")).write_bytes(oldsrc)
        (out/(k+".build49-reflection.json")).write_bytes(oldref)
        diff="".join(difflib.unified_diff(oldsrc.decode().splitlines(True),s.splitlines(True),fromfile=OLD,tofile=CHAIN,n=3))
        (out/(k+".diff")).write_text(diff)
        m={"original_sha256":digest(raw),"reflection_sha256":digest(r),"old_original_sha256":digest(oldsrc),"loop_sites":len(b["loop_sites"]),"bindings_changed":a["bindings"]!=b["bindings"],"status":"audit_only"}
        if k in DIRECT:
            try:
                edited,details=direct_port(oldsrc.decode(),s,k)
                m.update(status="direct_scheduler_transplanted",**details)
            except (ValueError,RuntimeError,KeyError,IndexError,AssertionError,TypeError) as e:
                m["direct_scheduler_blocker"]=str(e)
        if k in QUEUES and m["status"]=="audit_only":
            try:
                edited=poll_port(s,k);m["status"]="readonly_polls_transplanted"
            except (ValueError,RuntimeError) as e:m["poll_blocker"]=str(e)
        if k==instance_clip.KEY:
            m["instance_blocker"]="New raw gmem directory and GPU feedback ABI require a dedicated source/host port; old RESIDENT helper cannot be copied."
        if m["status"]!="audit_only":
            (out/(k+".candidate.metal")).write_text(edited);m["candidate_sha256"]=digest(edited.encode())
        report["kernels"][k]=m
        print(k,json.dumps(m,ensure_ascii=False),flush=True)
    report["remaining"]=["instance LOD residency and host feedback","mesh stream declaration retention","other Build 49 visibility/material/typed-side overrides"]
    write(out/"transplant-report.json",report)

def compile_candidates(src,out):
    out.mkdir(parents=True,exist_ok=True);r=json.loads((src/"transplant-report.json").read_text())
    need(r["chain"]==CHAIN and r["engine_pin"]==PIN,"Wrong source chain")
    for k,m in r["kernels"].items():
        if "candidate_sha256" not in m:continue
        p=src/(k+".candidate.metal")
        need(sha(p)==m["candidate_sha256"],"Candidate digest mismatch")
        need(sha(src/(k+".reflection.json"))==m["reflection_sha256"],"Reflection digest mismatch")
        air=out/(k+".air");lib=out/(k+"_b.metallib")
        math="safe" if m["status"]=="direct_scheduler_transplanted" else "relaxed"
        subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode="+math,"-fpreserve-invariance","-fwrapv","-fbracket-depth=1024",str(p),"-o",str(air)],check=True)
        subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
        with lib.open("rb") as f:need(f.read(4)==b"MTLB","Invalid Metal library")
        air.unlink();m["compiled_sha256"]=sha(lib)
        print("Compiled new ABI:",k,m["status"],flush=True)
    r["candidate_libraries"]=sum("compiled_sha256" in x for x in r["kernels"].values())
    r["ipa_generated"]=False
    write(out/"transplant-report.json",r)
    print("Candidate compilation complete; no IPA released before remaining shader/host corrections",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("mode",choices=["selftest","extract","compile"]);p.add_argument("paths",nargs="*",type=Path);a=p.parse_args()
    if a.mode=="selftest":selftest()
    elif a.mode=="extract":extract(*a.paths)
    else:compile_candidates(*a.paths)
