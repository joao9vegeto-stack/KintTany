"""Transition-specific direct traversal for the remaining two SDF kernels.
Adapt the proven per-instance workgroup model to their *current* MSL,
retaining their own cluster body and 768-word workgroup reduction.
No old binaries, no new ABI, no silent disabling of culling or SDF outputs.
"""
import hashlib,json,os,re,subprocess,sys
from pathlib import Path
CHAIN="17dcc21b8f59"
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
CASES={
 "12a52b683eec95c1":dict(sha="abc6da07dc85e6319ebe0f0ef4bafe71e475f2099f4005d8244646d0264e3485",candidate="cc4e43610e2322f874c33653192c5f9e5caa6576ab9649e19d233f58617ccb3e",packed=3868,job=3514,full=4522,span=4524,shift=4530,start=4568,end=4570,inner=10,outer=12,flush=13,scratch=89,mask=131,lane=162,local=250,raw=426,rawslot=6,init=(150,162),initend=164,carry=(184,800,802,928,930),flag=932,extra=(10478,456),slots=tuple(range(74,85,2))),
 "a39d5e8748386dea":dict(sha="422d83c24112e98cef3512ca8165825f8756a6e77ca212ae9a8618bca655080d",candidate="737398fb6798608f017cd619035f2cca9765aa8d4da1ec5d504dde0f19c6df2e",packed=3939,job=3581,full=4595,span=4597,shift=4603,start=4641,end=4643,inner=8,outer=10,flush=11,scratch=87,mask=124,lane=155,local=243,raw=441,rawslot=5,init=(143,155),initend=157,carry=(177,799,801,913),flag=915,extra=None,slots=tuple(range(72,83,2))),
}
TYPES=r'(?:bool|int|uint|float|half|(?:int|uint|float|half)[234])'
V=r'\b_\d+\b'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def name(n):return '_'+str(n)
def effects(t):
    return [l.strip() for l in t.splitlines() if 'atomic_fetch' in l or 'atomic_compare_exchange' in l or re.search(r'\(\*spvDescriptorSet0\.cp_s\d+\)\._m0\[.*?\]\s*=',l)]
def transform(k,s):
    c=CASES[k];need(digest(s)==c['sha'],'Input shader SHA differs '+k)
    prefix,body=s.split('kernel void main0(',1);body='kernel void main0('+body
    types={v:t for t,v in re.findall(r'\b('+TYPES+r') (_\d+)\b',body)}
    sig=body[:body.index('{')+1]
    a=body.index('            int '+name(c['packed'])+' = '+name(c['job'])+' + (-1);')
    endmark='/* dm_loop_site '+str(c['inner'])+': main0 */);'
    b=body.index('\n            }',body.index(endmark,a))+14
    outer='/* dm_loop_site '+str(c['outer'])+': main0 */);'
    d=body.index(outer,b)+len(outer)
    block=body[a:b];suffix=body[d:]
    need(block.count('{')==block.count('}') and suffix.count('}')==suffix.count('{')+1,'Scope extraction')
    need('cp_s1)' not in block+suffix and 'atomic_compare_exchange' not in block+suffix and 'return;' not in block+suffix,'Persistent ring escaped extraction')
    writes=effects(body[:a]+body[b:d])
    need(len(writes)==28 and sum('cp_s0)' in l for l in writes)==2 and all('cp_s0)' in l or 'cp_s1)' in l for l in writes),'Removed region contains non-scheduler writes')
    block=block.replace('int '+name(c['packed'])+' = '+name(c['job'])+' + (-1);','int '+name(c['packed'])+' = int(prag_object);',1)
    lo=block.index('            uint '+name(c['span'])+' =')
    hi=block.index('            bool '+name(c['end']+2)+' =',lo)
    span=block[lo:hi]
    need('uint(int(uint('+name(c['packed'])+') >> uint(18)))' in span and 'min(uint(' in span,'Original subjob span changed')
    replacement=''
    if k.startswith('12'):
        replacement+='            int _4530 = int(uint(int(uint(int(_4522)) >> uint(14)))) & 31;\n'
    replacement+='            int '+name(c['start'])+' = int(prag_lane);\n            uint '+name(c['end'])+' = '+name(c['full'])+';\n'
    block=block[:lo]+replacement+block[hi:]
    header=[]
    for i in range(c['raw'],c['raw']+20,2):
        l=re.search(r'(?m)^    float '+name(i)+r' = [^;]+;$',body)
        need(l is not None,'Raw map header input missing');header.append(l[0])
    if c['extra']:
        i=body.index('    bool '+name(c['extra'][0])+' =');j=body.index('    int '+name(c['extra'][1])+' =',i);header.append(body[i:j])
    ia=body.index('    uint '+name(c['init'][0])+' =');ib=body.index(';',body.index('    int '+name(c['initend'])+' =',ia))+1
    init=body[ia:ib]
    init=re.sub(r'    int '+name(c['init'][1])+r' = [^;]+;', '    int '+name(c['init'][1])+' = int(prag_lane);',init)
    need(not re.search(r'popcount\(',init),'Lane rank not replaced')
    header.append(init)
    header.append('    int '+name(c['carry'][0])+' = '+name(c['initend'])+';')
    header.extend('    int '+name(i)+' = 0;' for i in c['carry'][1:])
    header.append('    bool '+name(c['flag'])+' = false;')
    live={name(c['scratch']),name(c['mask']),name(c['lane']),name(c['local'])}|set(re.findall(V,'\n'.join(header)))
    live|={name(i) for i in c['slots']}
    own=set(re.findall(r'\b'+TYPES+r' (_\d+)\b',block));refs=set(re.findall(V,block))-own-live-set(re.findall(r'\b(_\d+)\(',block))
    need(not refs-set(types),'Unknown external consumer registers '+str(refs-set(types)))
    locals_=''.join('        '+types[v]+' '+v+' = '+('false' if types[v]=='bool' else '0')+';\n' for v in sorted(refs,key=lambda x:int(x[1:])))
    code=prefix+sig+'\n    uint dm_lg = 0u;\n    uint prag_lane = gl_LocalInvocationID.x;\n    threadgroup spvUnsafeArray<uint, 768> '+name(c['scratch'])+';\n    threadgroup uint prag_next;\n'
    code+='    float '+name(c['mask'])+' = as_type<float>((1u << prag_lane)-1u);\n    int '+name(c['lane'])+' = int(prag_lane);\n    float '+name(c['local'])+' = as_type<float>(prag_lane);\n'
    code+='\n'.join(header)+'\n'
    code+=''.join('    uint '+name(i)+' = 0u;\n' for i in c['slots'])
    code+='''    uint prag_base=(*spvDescriptorSet0.cp_c27)._m0[0].x;
    uint prag_stop=(*spvDescriptorSet0.cp_c27)._m0[0].y;
    uint prag_end=prag_stop>prag_base ? prag_stop-prag_base : 0u;
    uint prag_cursor=as_type<uint>((*spvDescriptorSet0.cp_c1)._m0[0].x)>>2u;
    if (prag_end<=1u || prag_cursor>=prag_end || prag_cursor==1u) return;
    uint prag_total=(*spvDescriptorSet0.cp_s0)._m0[1];
    if (!prag_total) return;
    if (prag_total>262144u) {
        if (prag_lane==0u) { atomic_fetch_min_explicit(&dm_loop.hit, OUTERu, memory_order_relaxed); atomic_store_explicit(dm_loop.abort,1u,memory_order_relaxed); }
        return;
    }
    for (uint i=prag_lane;i<768u;i+=32u) SCRATCH[i]=0u;
    threadgroup_barrier(mem_flags::mem_threadgroup);
    uint prag_steps=0u;
    for (;;) {
        if (prag_lane==0u) {
            uint ticket=0xffffffffu;
            if (dm_lg_go(prag_steps,dm_loop,OUTERu) && dm_lg_read_abort(dm_loop.abort)==0u)
                ticket=atomic_fetch_add_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s0)._m0[prag_cursor],1u,memory_order_relaxed);
            prag_next=ticket<prag_total ? ticket : 0xffffffffu;
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        uint prag_object=prag_next;
        threadgroup_barrier(mem_flags::mem_threadgroup);
        if (prag_object==0xffffffffu) break;
'''.replace('OUTERu',str(c['outer'])+'u').replace('SCRATCH',name(c['scratch']))
    code+=locals_+block+'\n        threadgroup_barrier(mem_flags::mem_threadgroup | mem_flags::mem_device);\n    }\n    threadgroup_barrier(mem_flags::mem_threadgroup | mem_flags::mem_device);'+suffix
    need(len(effects(block+suffix))==16 and effects(block+suffix)==effects(body[a:b]+suffix),'Output stores/atomics changed')
    need(code.count('{')==code.count('}') and code.endswith(suffix),'Reduction not byte identical')
    kernel=code[code.index('kernel void main0('):]
    need('cp_s1)' not in kernel and 'atomic_compare_exchange' not in kernel and 'dm_prag_nextgen_poll(' not in kernel,'Queue still live')
    code=code.replace('    int '+name(c['lane'])+' = int(prag_lane);\n    float '+name(c['local']), '    float '+name(c['local']),1)
    need(digest(code)==c['candidate'],'Local real-source regression candidate differs')
    return code,{'original_sha256':digest(s),'candidate_sha256':digest(code),'removed_scheduler_writes':len(writes),'preserved_output_operations':16,'consumer_temporaries':len(refs),'original_reduction_sha256':digest(suffix),'source_only':True}
def model():
    # Algebraic equivalence of original contiguous subjobs and one full
    # strided instance walk. Does not prove MSL runtime correctness.
    for n in range(262145):
        shift=(n>>14)&31
        stride=32<<shift
        jobs=(((n+31)//32)+(1<<shift)-1)>>shift
        assert jobs==(n+stride-1)//stride
        if jobs:assert (jobs-1)*stride<n<=jobs*stride
        assert sum((n+31-l)//32 for l in range(32))==n
    import random
    rng=random.Random(2664)
    for _ in range(1024):
        sizes=[rng.randrange(0,129) for j in range(rng.randrange(1,129))]
        groups=rng.randrange(1,129);tickets=list(range(len(sizes)));hist=[[0]*768 for _ in range(groups)];ref=[0]*768
        for j,n in enumerate(sizes):
            g=rng.randrange(groups)
            for i in range(n):
                bin=(j*13+i*7)%768
                hist[g][bin]+=1;ref[bin]+=1
        assert [sum(row[b] for row in hist) for b in range(768)]==ref
    print("262145 span and 1024 histogram scheduling model cases PASS",flush=True)
def prepare(src,out):
    model()
    out.mkdir(parents=True,exist_ok=True)
    old=json.loads((src/"restore-report.json").read_text())
    need(old["chain"]==CHAIN and old["engine_pin"]==PIN and old["source_count"]==70,"Wrong consolidated sources")
    report={"chain":CHAIN,"engine_pin":PIN,"base_run":52024143200,"kernels":{},"device_validated":False,"full_transplant_complete":False}
    for k in sorted(CASES):
        p=src/(k+".metal");r=src/(k+".json");m=old["kernels"][k]
        need(m["status"]=="ready" and sha(p)==m["source_sha256"] and sha(r)==m["reflection_sha256"],"Consolidated source provenance "+k)
        refl=json.loads(r.read_text())
        need((refl["chain"],refl["key"],refl["stage"],refl["entry"],refl["threadgroup_size"])==(CHAIN,k+"_b","cs","main0",[32,1,1]),"SDF ABI changed "+k)
        s,meta=transform(k,p.read_text())
        (out/(k+".candidate.metal")).write_text(s)
        (out/(k+".reflection.json")).write_bytes(r.read_bytes())
        meta.update(reflection_sha256=sha(r),status="direct_scheduler_candidate")
        report["kernels"][k]=meta
        print("[source]",k,meta,flush=True)
    (out/"transplant-report.json").write_text(json.dumps(report,indent=2)+"\n")
def compile(src,out):
    out.mkdir(parents=True,exist_ok=True)
    report=json.loads((src/"transplant-report.json").read_text())
    need(report["chain"]==CHAIN and report["engine_pin"]==PIN and set(report["kernels"])==set(CASES),"Wrong source report")
    for k,m in sorted(report["kernels"].items()):
        p=src/(k+".candidate.metal");r=src/(k+".reflection.json")
        need(sha(p)==m["candidate_sha256"]==CASES[k]["candidate"] and sha(r)==m["reflection_sha256"],"Candidate changed "+k)
        air=out/(k+".air");lib=out/(k+"_b.metallib")
        subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-mios-version-min=26.0","-c","-O1","-fmetal-math-mode=safe","-fpreserve-invariance","-fwrapv","-fbracket-depth=1024",str(p),"-o",str(air)],check=True)
        subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
        need(lib.read_bytes()[:4]==b"MTLB","Invalid metallib")
        air.unlink();m["compiled_sha256"]=sha(lib)
        print("[Metal]",k,"compiled on current ABI",flush=True)
    (out/"transplant-report.json").write_text(json.dumps(report,indent=2)+"\n")
if __name__=="__main__":
    {"prepare":prepare,"compile":compile}[sys.argv[1]](*map(Path,sys.argv[2:]))
