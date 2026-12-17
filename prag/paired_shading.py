"""Guarded depth-pair and material overrides. Inputs from the run 34 cache audit."""
import hashlib, json, re, subprocess
from pathlib import Path

data = json.loads(Path(__file__).with_name("paired_shading.json").read_text())
PAIRS = data['pairs']
VERTEX = {key for d,v,f in PAIRS for key in (d,v)}
FRAGMENT = {f for d,v,f in PAIRS}
MATERIAL = '4677fd9a4caac3f3'
KEYS = VERTEX | FRAGMENT

def require(cond, key):
    if not cond:
        raise ValueError("Unexpected paired shader layout: " + key)

# Maxwell SHFL.BFLY: width four, XOR 1 or 2. The following FSWZADD
# subtracts left from right (0x66), or top from bottom (0x5a).
# Match both operands and the defining call. Never hoist across a branch.
PAT = re.compile(
    r'^    uint (_\d+) = \((102|90)u >> \(\(gl_SubgroupInvocationID & 3u\) << 1u\)\) & 3u;\n'
    r'    float (_\d+) = \(as_type<float>\((_\d+)\) \* float4\(1\.0, -1\.0, 1\.0, 0\.0\)\[\1\]\) '
    r'\+ \((_\d+) \* float4\(1\.0, 1\.0, -1\.0, 1\.0\)\[\1\]\);', re.M)
SAMPLE = re.compile(r'^    (float[234]?) (_\d+) = .*?dm_pool_mark\([^,]+, (min\(uint\(int\(_\d+\)\), [^\n]+?->n\))\)\]\.sample\(.*?;$',re.M)

def gradients(s, key, trace):
    defs = dict(re.findall(r'^    int (_\d+) = (.*?);$',s,re.M))
    body = s.index('main0_out dm_body_main0(')
    hits = []
    def native(m):
        lane, mask, dest, other, x = m.groups()
        axis = 'x' if mask=='102' else 'y'
        block = s[body:m.start()]
        if block.count('{')-block.count('}') != 1:
            return m[0]
        call = defs.get(defs.get(other,''),'')
        a = re.fullmatch(r'(_\d+)\((_\d+), (_\d+), (_\d+), _\d+, gl_SubgroupInvocationID\)', call)
        if not a or defs.get(a[2]) != 'as_type<int>('+x+')' or defs.get(a[3]) != ('1' if axis=='x' else '2') or defs.get(a[4]) != '7171':
            return m[0]
        helper = s.split('int '+a[1]+'(thread const int& ',1)[-1].split('\n}',1)[0]
        require(' ^ ' in helper and 'spvSubgroupShuffle(' in helper,key)
        hits.append(dest)
        new = '    float '+dest+' = dfd'+axis+'('+x+');'
        if trace and len(hits)<=4:
            # Keep the old result as a comparator only. Neither path changes depth.
            old = m[0].replace('float '+dest+' =','float prag_old'+dest+' =')
            return old+'\n'+new+f'''
    if (prag_probe[0] && ((uint(gl_FragCoord.x) & 7u)==3u) && ((uint(gl_FragCoord.y) & 7u)==3u)) {{
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe + 2), 1u, memory_order_relaxed);
        if (!isfinite(prag_old{dest}) || !isfinite({dest}) || abs(prag_old{dest}-{dest}) > 1e-5f)
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe + 3), 1u, memory_order_relaxed);
    }}'''
        return new
    out = PAT.sub(native,s)
    require(len(hits)>=2,key+' gradient count '+str(len(hits)))
    return out,len(hits)

UV_MIX={'0378a2fec9573850':(257,259), '1407398bf8cd8493':(255,257)}
def uv_endpoints(s,k):
    # Exactly selecting one UV set must not evaluate an invalid unused
    # half2 or lose low bits at weight 1. Keep the original FMA in between.
    u,v=UV_MIX[k]
    for dest,first,second in ((u,'in.m_120.w','in.m_118.y'),(v,'in.m_118.x','in.m_118.z')):
        line=next(x for x in s.splitlines() if x.startswith('    float _'+str(dest)+' = fma('))
        require('fp_c8)._m0[17].w' in line and s.count(line)==1,k)
        old=line.split(' = ')[1]
        s=s.replace(line,'    float _'+str(dest)+' = (prag_w == 0.0f ? '+first+' : prag_w == 1.0f ? '+second+' : '+old[:-1]+');')
    anchor='    float _'+str(u)+' = (prag_w'
    return s.replace(anchor,'    float prag_w = (*spvDescriptorSet0.fp_c8)._m0[17].w;\n'+anchor)

AUDIT_VS='4b3a90969d075ca2'
def capture_vertex(s):
    # Distinct buckets for 256 vertex IDs. An atomic ticket selects just
    # one writer per bucket even when an index is referenced multiple times.
    for name in ('main0','main0_z'):
        a='vertex main0_out '+name+'('
        require(s.count(a)==1,name)
        s=s.replace(a,a+'device uint* pv_raw [[buffer(12)]], uint pv_vid [[vertex_id]], ')
    a='    out.m_39.w = _178;'
    require(s.count(a)==3 and '[[buffer(12)]]' in s,AUDIT_VS)
    s=s.replace(a,"""    if (pv_raw[0]) {
        uint pv_at = 64u + (pv_vid & 255u)*8u;
        if (atomic_exchange_explicit((device atomic_uint*)(pv_raw+pv_at),1u,memory_order_relaxed)==0u) {
            pv_raw[pv_at+1]=pv_vid;
            pv_raw[pv_at+2]=in.m_30.x;
            pv_raw[pv_at+3]=in.m_32.x;
            pv_raw[pv_at+4]=in.m_28.x;
            pv_raw[pv_at+5]=as_type<uint>(in.m_22.x);
            pv_raw[pv_at+6]=as_type<uint>(in.m_22.y);
            pv_raw[pv_at+7]=as_type<uint>(in.m_22.z);
        }
    }
"""+a,2)

    # Only redirect reads in the two native entry points. Leave the pull variant intact.
    for name in ('main0','main0_z'):
        start=s.index('{',s.index('vertex main0_out '+name+'('))+1
        end=s.index('\n}',start)
        body=s[start:end]
        require(body.count('in.m_30')>=2 and 'in.m_32.x' in body,name+' UV source')
        s=s[:start]+"""
    auto pv_uv0 = in.m_30;
    uint pv_n = pv_raw[29];
    if (pv_vid < pv_n) {
        device uint* pv_data = pv_raw + 2624u;
        uint pv_x = in.m_30.x, pv_y = in.m_32.x;
        uint pv_mode = 1u;
        if (pv_x == 0u && pv_y != 0u) {
            uint pv_host = pv_data[pv_vid];
            uint pv_hist = pv_data[2u*pv_n+2u*pv_vid];
            if (pv_host && pv_data[pv_n+pv_vid] == pv_y &&
                (pv_host & 0x7c00u) != 0x7c00u && (pv_host & 0x7c000000u) != 0x7c000000u) {
                pv_uv0.x = pv_host;
                pv_mode = 2u;
            } else if (pv_hist && pv_data[2u*pv_n+2u*pv_vid+1u] == pv_y &&
                (pv_hist & 0x7c00u) != 0x7c00u && (pv_hist & 0x7c000000u) != 0x7c000000u) {
                pv_uv0.x = pv_hist;
                pv_mode = 3u;
            }
        }
        device uint* pv_q = pv_data+4u*pv_n+3u*pv_vid;
        if (atomic_exchange_explicit((device atomic_uint*)pv_q,pv_mode,memory_order_relaxed)==0u) {
            pv_q[1]=pv_x;
            pv_q[2]=pv_y;
        }
    }
"""+body.replace('in.m_30','pv_uv0')+s[end:]
    return s

def capture_material(s,k):
    # Preserve the sampled values and raw MRT bit patterns before conversion.
    sites=list(SAMPLE.finditer(s))[:5]
    require([x[1] for x in sites]==['float3','float','float4','float4','float4'],k)
    anchor='    if (prag_probe[0] && ((uint(gl_FragCoord.x) & 7u)==3u) && ((uint(gl_FragCoord.y) & 7u)==3u)) {\n        uint ticket'
    require(s.count(anchor)==1,k)
    s=s.replace(anchor,'    bool pv_first=false;\n'+anchor)
    s=s.replace('        if (ticket==0u) {','''        if (all(abs(prag_uv)<float2(0.00001f)))
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+26),1u,memory_order_relaxed);
        if (ticket==0u) {
            pv_first=true;''')
    start=141 if k.startswith('1407') else 143
    lines=['    if (pv_first) {']
    for i,m in enumerate(sites):
        lines.append(f'        prag_probe[{64+i}]={m[3]};')
        for j in range(int(m[1][-1]) if m[1]!='float' else 1):
            val=m[2]+('.'+'xyzw'[j] if m[1]!='float' else '')
            lines.append(f'        prag_probe[{72+4*i+j}]=as_type<uint>({val});')
    for i in range(4):
        for j,c in enumerate('xyzw'):
            lines.append(f'        prag_probe[{92+4*i+j}]=as_type<uint>(out.m_{start+i*2}.{c});')
    lines+=['        prag_probe[27]=1u;', '    }','    return out;']
    require(s.index('    return out;')>s.index('    out.m_'+str(start+6)+'.w ='),k)
    return s.replace('    return out;', '\n'.join(lines),1)

def transform(k,raw,refl):
    j=json.loads(refl)
    require(hashlib.sha256(raw).hexdigest()==data['sources'][k] and j['key']==k+'_b' and j['chain']=='7752ec7001b4',k)
    s=raw.decode()
    if k in VERTEX:
        require(j['stage']=='vs' and '[[position, invariant]]' in s and 'main0_z(' in s,k)
        if k==AUDIT_VS: s=capture_vertex(s)
        return s,dict(stage='vs',vertex_capture=k==AUDIT_VS,math='safe',preserve_invariance=True)
    require(k in FRAGMENT and j['stage']=='ps' and s.count('early_fragment_tests')==2 and '[[buffer(12)]]' not in s,k)
    if k in UV_MIX: s=uv_endpoints(s,k)
    s,n=gradients(s,k,True)
    s,m=re.subn(r'(fragment main0_out(?:_u)? main0(?:_u)?\()',r'\1device uint* prag_probe [[buffer(12)]], ',s)
    require(m==2 and s.count('= dm_body_main0(')==2 and s.count('main0_out dm_body_main0(')==1,k)
    s=s.replace('main0_out dm_body_main0(', 'main0_out dm_body_main0(device uint* prag_probe, ').replace('= dm_body_main0(', '= dm_body_main0(prag_probe, ')
    sample=SAMPLE.search(s)
    require(sample is not None and 'fp_c24 ' in s,k)
    value=sample[2]+('.x' if sample[1]!='float' else '')
    s=s[:sample.end()]+f'''
    if (prag_probe[0] && ((uint(gl_FragCoord.x) & 7u)==3u) && ((uint(gl_FragCoord.y) & 7u)==3u)) {{
        uint ticket = atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+1), 1u, memory_order_relaxed);
        if (ticket==0u) {{
            prag_probe[10]=as_type<uint>((*spvDescriptorSet0.fp_c24)._m0[0].x);
            prag_probe[11]={sample[3]};
            prag_probe[12]=as_type<uint>({value});
            prag_probe[13]=uint(gl_FragCoord.x);
            prag_probe[14]=uint(gl_FragCoord.y);
        }}
    }}'''+s[sample.end():]
    if k in UV_MIX:
        u,v=UV_MIX[k]
        a='        if (ticket==0u) {'
        require(s.count(a)==1,k)
        s=s.replace(a,f"""
        float2 prag_uv=float2(_{u},_{v});
        if (!all(isfinite(prag_uv))) atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+16),1u,memory_order_relaxed);
        else if (all(prag_uv==float2(0.0f))) atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+17),1u,memory_order_relaxed);
        if (ticket==0u) {{
            prag_probe[18]=as_type<uint>(prag_w);
            prag_probe[19]=as_type<uint>(prag_uv.x);
            prag_probe[20]=as_type<uint>(prag_uv.y);
            prag_probe[21]=as_type<uint>(in.m_120.w);
            prag_probe[22]=as_type<uint>(in.m_118.x);
            prag_probe[23]=as_type<uint>(in.m_118.y);
            prag_probe[24]=as_type<uint>(in.m_118.z);
            prag_probe[25]=1u;""")
        s=capture_material(s,k)
    return s,dict(stage='ps',material_capture=k in UV_MIX,native_gradients=n,first_site=sample[2],safe_uv=k in UV_MIX)

def compile_vertex(ios_metal,p,lib):
    # Bypass the relaxed-math PCH for both sides of every pair.
    cc,link=ios_metal.tools()
    require(cc.count('-fmetal-math-mode=relaxed')==1 and '-fpreserve-invariance' in cc,p.name)
    cmd=['-fmetal-math-mode=safe' if a=='-fmetal-math-mode=relaxed' else a for a in cc]
    if ios_metal.METAL4 in p.read_bytes():
        cmd.append(ios_metal.METAL4_FLAG)
    air=str(p.with_suffix('.air'))
    subprocess.run(cmd+ios_metal.DEPTH+[str(p),'-o',air],check=True)
    subprocess.run([*link,air,'-o',str(lib)],check=True)

def validate(source):
    """Fail in the Linux audit before reserving an Apple runner."""
    require(len(VERTEX)==32 and len(FRAGMENT)==21 and len(PAIRS)==21,'cohort')
    total=0
    for key in sorted(KEYS):
        raw=(source/(key+'.metal')).read_bytes()
        refl=(source/(key+'.json')).read_bytes()
        code,meta=transform(key,raw,refl)
        if key in VERTEX:
            require(code.count('pv_raw [[buffer(12)]]')==2 if key==AUDIT_VS else code.encode()==raw,key)
        else:
            require(code.count('prag_probe [[buffer(12)]]')==2 and code.count('= dm_body_main0(prag_probe, ')==2,key)
            require(code.count('.sample(')==raw.count(b'.sample(') and code.count('early_fragment_tests')==2,key)
            total+=meta['native_gradients']
    _,extra=gradients((source/(MATERIAL+'.metal')).read_text(),MATERIAL,False)
    require(total==494 and extra==4,'derivative sites')
    print('Verified 32 vertex and 21 material shaders, 498 native derivatives including visibility resolve',flush=True)
