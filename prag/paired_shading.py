"""Guarded depth-pair and material overrides. Inputs from the run 34 cache audit."""
import hashlib, json, re, subprocess
from pathlib import Path

data = json.loads(Path(__file__).with_name("paired_shading.json").read_text())
PAIRS = data['pairs']
VERTEX = {key for d,v,f in PAIRS for key in (d,v)}
FRAGMENT = {f for d,v,f in PAIRS}
MATERIAL = '4677fd9a4caac3f3'
COVERAGE = set(data['coverage'])
KEYS = VERTEX | FRAGMENT | COVERAGE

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
    body = s.index('fragment void main0(' if key in COVERAGE else 'main0_out dm_body_main0(')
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

def atomic_marks(s, key):
    # Other lanes update this word with atomic OR. Access it atomically on both paths.
    old='if (!(*w & b)) atomic_fetch_or_explicit('
    require(s.count(old)==1,key)
    return s.replace(old,'if (!(atomic_load_explicit(reinterpret_cast<device atomic_uint*>(w), memory_order_relaxed) & b)) atomic_fetch_or_explicit(')

def transform(k,raw,refl):
    j=json.loads(refl)
    require(hashlib.sha256(raw).hexdigest()==data['sources'][k] and j['key']==k+'_b' and j['chain']=='7752ec7001b4',k)
    s=raw.decode()
    if k in VERTEX:
        require(j['stage']=='vs' and '[[position, invariant]]' in s and 'main0_z(' in s,k)
        return s,dict(stage='vs',math='safe',preserve_invariance=True)
    s=atomic_marks(s,k)
    if k in COVERAGE:
        require(j['stage']=='ps' and s.count('discard_fragment();')==1 and
                'early_fragment_tests' not in s and s.count('fragment void main0(')==1,k)
        # No device counter stores before alpha discard. Use the same UV
        # derivative lowering as the corresponding material shader.
        s,n=gradients(s,k,False)
        require(n==4 and 'prag_probe' not in s and s.count('.sample(')==raw.count(b'.sample('),k)
        return s,dict(stage='ps',coverage=True,native_gradients=n)
    require(k in FRAGMENT and j['stage']=='ps' and s.count('early_fragment_tests')==2 and '[[buffer(12)]]' not in s,k)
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
    # A regular stride of eight always hit the same phase of the 4x4 alpha
    # screen. Jitter the sample within each tile, identically on paired frames.
    test='((uint(gl_FragCoord.x) & 7u)==3u) && ((uint(gl_FragCoord.y) & 7u)==3u)'
    s=s.replace(test,'((uint(gl_FragCoord.x)&7u)==((uint(gl_FragCoord.y)>>3u)&7u)) && ((uint(gl_FragCoord.y)&7u)==((uint(gl_FragCoord.x)>>3u)&7u))')
    # Count all surviving invocations on traced frames, including draws
    # with no hit at the sparse sample site. Track screen quadrant and
    # sampled RGB sums for the first render target before blending.
    col=re.search(r'float4 (m_\d+) \[\[color\(0\)\]\]',s)[1]
    anchor='    dm_blend0(out, dm_blend);'
    require(s.count(anchor)==1,k)
    s=s.replace(anchor,f"""
    if (prag_probe[0]) {{
        uint quadrant = uint(gl_FragCoord.x >= 480.f) + 2u*uint(gl_FragCoord.y >= 270.f);
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+16u+quadrant),1u,memory_order_relaxed);
        if (((uint(gl_FragCoord.x)&7u)==((uint(gl_FragCoord.y)>>3u)&7u)) && ((uint(gl_FragCoord.y)&7u)==((uint(gl_FragCoord.x)>>3u)&7u))) {{
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+24),1u,memory_order_relaxed);
        float3 rgb=out.{col}.xyz;
        if (all(isfinite(rgb))) {{
            uint3 q=uint3(saturate(rgb)*255.f+0.5f);
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+20),q.x,memory_order_relaxed);
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+21),q.y,memory_order_relaxed);
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+22),q.z,memory_order_relaxed);
        }} else atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+23),1u,memory_order_relaxed);
        }}
    }}
"""+anchor)
    return s,dict(stage='ps',native_gradients=n,first_site=sample[2])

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
            require(code.encode()==raw,key)
        elif key in COVERAGE:
            require(meta['coverage'] and 'discard_fragment();' in code,key)
            total+=meta['native_gradients']
        else:
            require(code.count('prag_probe [[buffer(12)]]')==2 and code.count('= dm_body_main0(prag_probe, ')==2,key)
            require(code.count('.sample(')==raw.count(b'.sample(') and code.count('early_fragment_tests')==2,key)
            total+=meta['native_gradients']
    _,extra=gradients((source/(MATERIAL+'.metal')).read_text(),MATERIAL,False)
    require(len(COVERAGE)==4 and total==510 and extra==4,'derivative sites')
    print('Verified 32 vertex and 21 material shaders, 4 alpha shaders and 514 native derivatives including visibility resolve',flush=True)
