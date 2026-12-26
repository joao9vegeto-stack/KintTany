"""Semantic source rebase for the pinned translator's native quad lowering.
The old SHFL helper was replaced by native QuadSwap in upstream 11c9ed572.
Retain the current descriptor layout and control flow. Refuse unproved sites.
"""
import re
from collections import Counter
import paired_shading as pair, visibility_id as vid

def need(ok,msg):
    if not ok:raise ValueError(msg)
ID=r"_\d+"
DECL=re.compile(r"(?m)^\s+(?:int|uint|float|half) ("+ID+r")\s*=\s*([^;\n]+);")
def defs(s):return dict(DECL.findall(s))
def strip(s):
    s=s.strip()
    while s.startswith("(") and s.endswith(")"):
        depth=0
        for i,c in enumerate(s):
            if c=="(":depth+=1
            elif c==")":depth-=1
            if depth==0:break
        if i!=len(s)-1:break
        s=s[1:-1].strip()
    return s
def resolve(s,d,depth=0,bits=False):
    need(depth<32,"SSA alias cycle")
    s=strip(s)
    if re.fullmatch(ID,s) and s in d:
        return resolve(d[s],d,depth+1,bits)
    if bits:
        m=re.fullmatch(r"as_type<(?:int|uint|float)>\((.*)\)",s)
        if m:return resolve(m[1],d,depth+1,bits)
    return s
def equal(a,b,d,bits=False):return resolve(a,d,bits=bits)==resolve(b,d,bits=bits)
def scalar(s,d):
    return re.sub(r"[uUlL]+$","",resolve(s,d))
def swap_proof(other,x,axis,d,source):
    expr=resolve(other,d,bits=True)
    m=re.fullmatch(r"(spvQuadSwap|quad_shuffle_xor|spvSubgroupShuffleXor|simd_shuffle_xor)\(\s*(.+),\s*([^,]+)\s*\)",expr)
    lane=1 if axis=="x" else 2
    if m:
        fn,val,idx=m.groups()
        if fn=="spvQuadSwap":
            # Verify actual helper semantics, not the name alone.
            if not re.search(r"return\s+quad_shuffle_xor\(\s*value\s*,\s*dir\s*\+\s*1u?\s*\);",source):return False
            expected=lane-1
        elif fn=="quad_shuffle_xor":expected=lane
        else:
            # Full SIMD XOR of lanes 1/2 is not sufficient evidence of quad
            # semantics if the original mask/quad provenance has been lost.
            return False
        return scalar(idx,d)==str(expected) and equal(val,x,d,True)
    # Original masked SHFL helper. Check all original constraints.
    m=re.fullmatch(r"(_\d+)\((_\d+), (_\d+), (_\d+), _\d+, gl_SubgroupInvocationID\)",expr)
    if not m:return False
    fn,val,idx,mask=m.groups()
    if scalar(idx,d)!=str(lane) or scalar(mask,d)!="7171" or not equal(val,x,d,True):return False
    sig="int "+fn+"(thread const int& "
    if sig not in source:return False
    helper=source.split(sig,1)[1].split("\n}",1)[0]
    return " ^ " in helper and "spvSubgroupShuffle(" in helper

def axes(s):
    return Counter(re.findall(r"\bdfd([xy])\s*\(",s))
def gradient_port(s,k,wanted):
    # Match the two FSWZADD sign-mask equations, including optional direct
    # bitcast of the new native QuadSwap expression. Do not cross a branch.
    pattern=re.compile(
        r"(?m)^    uint ("+ID+r") = \((102|90)u >> \(\(gl_SubgroupInvocationID & 3u\) << 1u\)\) & 3u;\n"
        r"    float ("+ID+r") = \((.+?) \* float4\(1\.0, -1\.0, 1\.0, 0\.0\)\[\1\]\) "
        r"\+ \(("+ID+r") \* float4\(1\.0, 1\.0, -1\.0, 1\.0\)\[\1\]\);")
    body=s.index("main0_out dm_body_main0(")
    d=defs(s);hits=Counter()
    def native(m):
        mask=m[2];dest=m[3];other=m[4];x=m[5];axis="x" if mask=="102" else "y"
        block=s[body:m.start()]
        if m.start()<body or block.count("{")-block.count("}")!=1:return m[0]
        if len(re.findall(r"\b"+m[1]+r"\b",s))!=3:return m[0]
        if not swap_proof(other,x,axis,d,s):return m[0]
        hits[axis]+=1
        return "    float "+dest+" = dfd"+axis+"("+x+");"
    out=pattern.sub(native,s)
    need(hits==wanted,f"{k}: proven derivative sites {dict(hits)} != historical {dict(wanted)}")
    return out,dict(hits)

def uv_port(s,k,old):
    d=defs(s)
    pat=re.compile(r"(?m)^    float ("+ID+r") = fma\(("+ID+r"), \(\*spvDescriptorSet0\.fp_c8\)\._m0\[17\]\.w, ("+ID+r")\);$")
    def delta(expr,a,b):
        expr=resolve(expr,d)
        m=re.fullmatch(r"(.+?)\s*-\s*(.+)",expr)
        if m and equal(m[1],b,d) and equal(m[2],a,d):return True
        m=re.fullmatch(r"(.+?)\s*\+\s*(.+)",expr)
        if not m:return False
        for left,right in ((m[1],m[2]),(m[2],m[1])):
            neg=resolve(left,d)
            if neg.startswith("-") and equal(neg[1:],a,d) and equal(right,b,d):return True
        return False
    # The semantic locations are unchanged; generated member names are not.
    def locations(t):
        pairs=re.findall(r"float4 (m_\d+) \[\[user\(locn([01])\)\]\]",t)
        need(len(pairs)==2 and {l for _,l in pairs}=={"0","1"},"Ambiguous UV varying layout")
        return {l:"in."+v for v,l in pairs}
    before=locations(old);now=locations(s)
    need(before=={"0":"in.m_120","1":"in.m_118"},"Unexpected legacy UV locations")
    a,b=now["0"],now["1"]
    pairs=[(a+".w",b+".y"),(b+".x",b+".z")]
    chosen={}
    for m in pat.finditer(s):
        for a,b in pairs:
            if equal(m[3],a,d) and delta(m[2],a,b):
                need((a,b) not in chosen,"Ambiguous UV interpolation")
                chosen[a,b]=m
    need(set(chosen)==set(pairs),"UV base/difference dataflow not proven")
    for (a,b),m in sorted(chosen.items(),key=lambda q:q[1].start(),reverse=True):
        expr=m[0].split(" = ",1)[1][:-1]
        w="(*spvDescriptorSet0.fp_c8)._m0[17].w"
        s=s[:m.start()]+"    float "+m[1]+" = ("+w+" == 0.0f ? "+a+" : "+w+" == 1.0f ? "+b+" : "+expr+");"+s[m.end():]
    return s
def apply(k,new,old,patched,ref):
    need(ref["stage"]=="ps","Not fragment shader")
    want=axes(patched)-axes(old);s=new;hits={}
    if k in pair.UV_MIX:s=uv_port(s,k,old)
    if want:s,hits=gradient_port(s,k,want)
    need(s.count(".sample(")==new.count(".sample("),"Texture sampling changed")
    need(s.count("discard_fragment(")==new.count("discard_fragment("),"Original discard changed")
    if k in (vid.OPAQUE,vid.ALPHA):
        # typed() appends an extra wrapper, intentionally duplicating the
        # wrapper's alpha discard. The original shared body stays identical.
        pre=s
        typed=vid.typed(s,k)
        need(typed.startswith(pre+"\n"),"Original shader modified by typed entry")
        extra=typed[len(pre):]
        need(extra.count("dm_body_main0(")==1 and ".sample(" not in extra,"New wrapper changed material body")
        s=pre+extra.replace("prag_probe[0]","0u")
        need("prag44_uint(" in s,"Typed visibility entry missing")
    elif not want and k!=vid.MATERIAL_Z and k not in pair.UV_MIX:
        need(False,"No verified gameplay transformation for changed material")
    return s,{"native_gradients":hits,"uv_endpoint_fix":k in pair.UV_MIX,"typed_visibility":k in (vid.OPAQUE,vid.ALPHA),"diagnostic_only_retired":k==vid.MATERIAL_Z}
def selftest():
    d={"_1":"in.m_120.w","_2":"-_1","_3":"in.m_118.y","_4":"_2 + _3","_5":"as_type<int>(_1)","_6":"spvQuadSwap(_5, 0u)","_7":"quad_shuffle_xor(_5, 2u)"}
    assert equal("_1","in.m_120.w",d)
    assert swap_proof("_6","_1","x",d,"return quad_shuffle_xor(value, dir + 1);")
    assert not swap_proof("_6","_1","y",d,"return quad_shuffle_xor(value, dir + 1);")
    assert swap_proof("_7","_1","y",d,"")
    assert not swap_proof("_7","_3","y",d,"")
    print("Semantic quad/dataflow guards PASS",flush=True)
def replay(root):
    import json,hashlib
    from pathlib import Path
    root=Path(root);ev=root/"evidence"
    report=json.loads((root/"restore-report.json").read_text())
    need(report["chain"]=="17dcc21b8f59","Wrong evidence chain")
    tested=0;derivatives=0;uv=0
    for k,m in report["kernels"].items():
        reason=m.get("reason","")
        if "derivative sites" not in reason and "UV base" not in reason:continue
        new=(ev/(k+".current.metal")).read_text()
        old=(ev/(k+".legacy.metal")).read_text()
        patched=(ev/(k+".patched.metal")).read_text()
        raw=(ev/(k+".current.json")).read_bytes()
        need(hashlib.sha256(new.encode()).hexdigest()==m["current_source_sha256"],"Current evidence changed")
        need(hashlib.sha256(raw).hexdigest()==m["reflection_sha256"],"Reflection evidence changed")
        result,details=apply(k,new,old,patched,json.loads(raw))
        need(axes(result)-axes(new)==axes(patched)-axes(old),"Derivative regression "+k)
        derivatives+=sum(details["native_gradients"].values())
        uv+=int(details["uv_endpoint_fix"])*2
        tested+=1
        print("[material replay]",k,details,flush=True)
    need((tested,derivatives,uv)==(22,498,4),"Incomplete actual-source regression")
    print("22 real shaders, 498 derivative sites, 4 UV endpoints PASS",flush=True)
if __name__=="__main__":
    import sys
    selftest()
    if len(sys.argv)>1:replay(sys.argv[1])
