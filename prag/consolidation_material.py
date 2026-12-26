"""Recover material fixes directly on the current MSL. No old argument-buffer layout."""
import re
import paired_shading as pair, visibility_id as vid
def need(ok,msg):
    if not ok:raise ValueError(msg)
def count(s):return len(re.findall(r'\bdfd[xy]\s*\(',s))
def apply(k,new,old,patched,ref):
    need(ref["stage"]=="ps","Not a fragment shader")
    # The old probes only collected diagnostic evidence. The new code retains
    # real gameplay operations; no probe buffer required for derivative-only paths.
    expect=count(patched)-count(old)
    s=new
    if k in pair.UV_MIX:
        pat=r'(?m)^    float (_\d+) = fma\((_\d+), \(\*spvDescriptorSet0\.fp_c8\)\._m0\[17\]\.w, (_\d+)\);$'
        matches=list(re.finditer(pat,s))
        need(len(matches)==2,"Cannot prove UV interpolation pair in new MSL")
        # Resolve the original dataflow, rather than assuming SSA register IDs.
        defs=dict(re.findall(r'(?m)^    (?:float|float2|float4) (_\d+) = (.*?);$',s))
        axes=[("in.m_120.w","in.m_118.y"),("in.m_118.x","in.m_118.z")]
        for m,(a,b) in zip(matches,axes):
            need(defs.get(m[3])==a and defs.get(m[2]) in (b+" - "+a,"("+b+" - "+a+")"),"New UV source dataflow differs")
        for m,(a,b) in reversed(list(zip(matches,axes))):
            expr=m[0].split(" = ",1)[1][:-1]
            w="(*spvDescriptorSet0.fp_c8)._m0[17].w"
            s=s[:m.start()]+"    float "+m[1]+" = ("+w+" == 0.0f ? "+a+" : "+w+" == 1.0f ? "+b+" : "+expr+");"+s[m.end():]
    if expect:
        s,n=pair.gradients(s,k,False)
        need(n==expect,"Derivative coverage differs: "+str(n)+"/"+str(expect))
    if k in (vid.OPAQUE,vid.ALPHA):
        s=vid.typed(s,k)
        s=s.replace("prag_probe[0]","0u")
        need("prag44_uint(" in s,"Typed visibility entry missing")
    elif not expect and k!=vid.MATERIAL_Z:
        need(False,"No verified gameplay transformation for changed material")
    # MATERIAL_Z was a comparison-only trace; current unmodified body is kept.
    need(s.count(".sample(")==new.count(".sample("),"Unexpected texture sampling change")
    need(s.count("discard_fragment(")==new.count("discard_fragment("),"Unexpected discard change")
    return s,{"native_gradients":expect,"uv_endpoint_fix":k in pair.UV_MIX,"typed_visibility":k in (vid.OPAQUE,vid.ALPHA),"diagnostic_only_retired":k==vid.MATERIAL_Z}
