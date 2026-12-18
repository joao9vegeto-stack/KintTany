"""Guarded visibility ID transport for the native RE Engine mesh passes."""
import re

OPAQUE = '6c47597348ba33c1'
ALPHA = 'a9c1f9ea0c76a54c'
MATERIAL_Z = '93590d7bd6125d1c'
# Guest table slot, lookup's bounds predicate and stage array.
# The object wrapper hands off word 0 before the mesh body starts. Use a new
# local, never the payload or an unused-looking word in the guest array.
MESH = {
    '5aab38bb5ba67ef7': ('_106','_2098','_74'),
    '28ef097c07ceb429': ('_96','_2060','_72'),
    '765e6d9d2588ce70': ('_103','_1609','_72'),
}
PARAM='device uint* prag_probe [[buffer(12)]]'


def require(x,msg):
    if not x:
        raise ValueError('Prag visible IDs: '+msg)


def mesh(s,k):
    slot,valid,words=MESH[k]
    require('user(locn6)' not in s and s.count('uint dm_pid [[primitive_id]];')==1,k)
    require('as_type<int>('+slot+') << 7;' in s or 'as_type<int>('+slot+') * 128;' in s,k)
    s=s.replace('uint dm_pid [[primitive_id]];', 'uint dm_pid [[primitive_id]];\n    uint prag44_id [[user(locn6)]];')
    # Thread-local return via reference. Each lane loads the same cluster
    # already used by this group, before it looks up any vertex addresses.
    anchor='void dm_stage_body('
    require(s.count(anchor)==1 and s.count('    dm_stage_body(')==2,k)
    s=s.replace(anchor, anchor+'thread uint& prag44_cluster, ')
    s=s.replace('    dm_stage_body(', '    uint prag44_cluster = 0xffffffffu;\n    dm_stage_body(prag44_cluster, ')
    line=next(line for line in s.splitlines() if line.startswith('    float '+slot+' = as_type<float>(select('))
    require(valid in line and s.count(line)==1,k)
    s=s.replace(line,line+'\n    if ('+valid+') prag44_cluster = as_type<uint>('+slot+');')
    anchor='p.dm_pid = '+words+'[b + 0u];'
    require(s.count(anchor)==2 and s.count('dm_out.set_primitive(n, p);')==2,k)
    s=s.replace(anchor,anchor+'''
        // The guest emits (visible_cluster << 7) | triangle, for n < 126.
        // Keep the system value for other pipeline pairs and for comparison.
        p.prag44_id = prag44_cluster != 0xffffffffu ? (prag44_cluster << 7u) | n : p.dm_pid;
        if (prag_probe[0]) {
            if (prag44_cluster == 0xffffffffu)
                atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+21),1u,memory_order_relaxed);
            else if (p.prag44_id != p.dm_pid)
                atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+22),1u,memory_order_relaxed);
        }''')
    return s


def typed(s,k):
    # Preserve the guest's original body, sampling, alpha discard and return
    # types. Only the new mesh-paired entry takes the explicit flat ID.
    require(k in (OPAQUE,ALPHA) and 'user(locn6)' not in s,k)
    require('gl_FragCoord.z' in s and 'gl_PrimitiveID [[primitive_id]]' in s,k+' semantics')
    marker='fragment main0_out_u main0_u('
    require(s.count(marker)==1,k+' typed signature')
    a=s.index(marker)
    start=s.rfind('\n',0,a)+1
    end=s.index('\n}',a)+2
    variant=s[start:end].replace(marker,'fragment main0_out_u prag44_uint(')
    require('dm_body_main0(' in variant and 'return r;' in variant,k+' body')
    decl='struct prag44_in {\n'
    init=''
    if 'main0_in in [[stage_in]]' in variant:
        fields=s.split('struct main0_in\n{',1)[1].split('};',1)[0]
        names=re.findall(r'\b(\w+)\s+\[\[user\(',fields)
        require(names and fields.count(';')==len(names),k+' stage inputs')
        decl+=fields
        init='main0_in in; '+' '.join('in.'+v+' = prag_in.'+v+';' for v in names)
        variant=variant.replace('main0_in in [[stage_in]]','prag44_in prag_in [[stage_in]]')
    else:
        require('[[stage_in]]' not in variant,k+' unexpected input')
        variant=variant.replace('prag44_uint(','prag44_uint(prag44_in prag_in [[stage_in]], ')
    decl+='    uint prag44_id [[user(locn6), flat]];\n};\n'
    if PARAM not in variant:
        require('[[buffer(12)]]' not in s,k+' probe')
        variant=variant.replace('prag44_uint(','prag44_uint('+PARAM+', ')
    # Reconstruct the low word directly in integer space, including ID 0.
    # Verify the lane assigned to it by the original body before overriding.
    pid=re.search(r'float (_\d+) = as_type<float>\((?:int\()?gl_PrimitiveID\)?\);',s)
    target=re.search(r'out\.(m_\d+)\.x = '+pid[1]+';',s) if pid else None
    require(target and 'r.'+target[1]+'_ui = as_type<uint4>(out.'+target[1]+');' in variant,k+' ID layout')
    require(variant.count('gl_PrimitiveID')==2,k+' pid argument')
    variant=variant.replace('gl_PrimitiveID [[primitive_id]]','prag_builtin [[primitive_id]]')
    code=init+'''
    uint gl_PrimitiveID = prag_in.prag44_id;
    if (prag_probe[0] && (uint(gl_FragCoord.x)&15u)==7u && (uint(gl_FragCoord.y)&15u)==7u) {
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+30),1u,memory_order_relaxed);
        if (prag_builtin != gl_PrimitiveID)
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+31),1u,memory_order_relaxed);
    }'''
    variant=variant.replace('\n{','\n{\n    '+code,1)
    variant=variant.replace('return r;', 'if (dm_ui0) r.'+target[1]+'_ui.x = gl_PrimitiveID;\n    return r;')
    return s+'\n'+decl+variant+'\n'


def patch_geo(geo,once):
    a='    id<MTLFunction> ff = d.fragmentFunction ?: mtk_nop_fragment();'
    geo=once(geo,a,a+'''
    // Only integer visibility passes of the identified program pairs.
    // Leave depth-only passes, other material programs and logic operations alone.
    id<MTLFunction> prag_original = nil;
    if (TARGET_OS_IPHONE && !ts && fs && !k->logic && !k->atest && fs->ulib &&
        d.colorAttachments[0].pixelFormat == MTLPixelFormatRG32Uint &&
        ((!strcmp(fs->key,"6c47597348ba33c1_b") &&
          (!strcmp(ms->key,"5aab38bb5ba67ef7_b") || !strcmp(ms->key,"28ef097c07ceb429_b"))) ||
         (!strcmp(fs->key,"a9c1f9ea0c76a54c_b") && !strcmp(ms->key,"765e6d9d2588ce70_b")))) {
        NSError *pv_err = nil;
        id<MTLFunction> native = side_spec(fs->ulib,@"prag44_uint",1u,0,0,0,0,0,&pv_err);
        if (native && fn_args_match(fs,native)) {
            prag_original = ff;
            ff = native;
        } else MLOG("[prag-id44] unavailable %s: %s",fs->key,pv_err.localizedDescription.UTF8String ?: "argument layout");
    }''')
    a='    id<MTLRenderPipelineState> ps = dev_mps(m, error);'
    return once(geo,a,'''    NSError *pv_build_error = nil;
    id<MTLRenderPipelineState> ps = prag_original ? dev_mps(m,&pv_build_error) : dev_mps(m,error);
    if (prag_original) {
        if (!ps || ps.maxTotalThreadgroupsPerMeshGrid == 0) {
            MLOG("[prag-id44] fallback %s/%s %s",ms->key,fs->key,pv_build_error.localizedDescription.UTF8String ?: "empty grid");
            m.fragmentFunction = fn_dev_b(prag_original, off);
            m4 = nil;
            ps = dev_mps(m,error);
        } else MLOG("[prag-id44] integer path %s/%s",ms->key,fs->key);
    }''')
