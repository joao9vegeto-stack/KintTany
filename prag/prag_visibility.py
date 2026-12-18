"""Guarded iOS Metal overrides for the observed visibility passes."""
import hashlib, json, sys, re
if __package__:
    from . import visibility_id as vid, paired_shading as pair
else:
    import visibility_id as vid, paired_shading as pair
from pathlib import Path

EXPECTED = {
    "28ef097c07ceb429": "645d7966a076a5896ac40f7b9bbc5b80a0855033de1d18498741a8f3461aa2c7",
    "47e06653b04a2754": "edfb29c8054e83adaf67607d2b17768b119145729a851f7e306e9c167799d325",
    "5aab38bb5ba67ef7": "563d7f7a85ba3592c05ef34f04143bca01707ebc779f7f814fcb6a1326988684",
    "6fe3f4e09fe3b62e": "9222c3817e6c3d84efd0565b8b2029a85f0cd3d118968f007f68ed7934bb3ab9",
    "765e6d9d2588ce70": "397d93d2c299e306d08d3da9f6edbd470dc3c34ef50debba539c3a55217e3ec9",
    "8c5c04d0a422924d": "9451b7d84a3655104bdb49a9d6ef8d3d629857565f8c54fc7d9e18a6663cedb1",
    "a1e5202e135fcde7": "0efd349642dd64ffe91e20444cb1ceeed9e36cf5a8e81d95e84c6548d5eaf8cd"
}
CHAIN = "7752ec7001b4"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def variant(key, raw, reflection):
    check(raw and sha(raw) == EXPECTED[key], 'MSL divergente ' + key)
    r = json.loads(reflection)
    check(r['chain'] == CHAIN and r['key'] == key + '_b' and r['stage'] == 'ms'
          and r['mesh_stage']['threads'] == 32 and not r['mesh_stage']['task'], 'Reflexão divergente ' + key)
    s = raw.decode()
    slots = re.findall(r'uint np = min\((_[0-9]+\[[0-9]+\]) >> 24, 126u\);', s)
    check(len(slots) == 2 and slots[0] == slots[1], 'Leituras incompatíveis ' + key)
    word = slots[0]
    arr = word.split('[')[0]
    w = list(re.finditer(r'^    (' + re.escape(word) + r' = uint\(_[0-9]+\);)$', s, re.M))
    check(len(w) == 1, 'Escrita inesperada ' + key)
    start = s.index('void dm_stage_body(')
    before = s[start:w[0].start()]
    check(before.count('{') - before.count('}') == 1 and not re.search(r'\breturn\b', before), key)
    calls=re.findall(r'^    (dm_stage_body\(.*?\);)$',s,re.M)
    check(len(calls)==2 and calls[0]==calls[1],key)
    call=calls[0]
    check(s.count(call) == 2 and s.count('dm_stage_body(') == 3 and
          s.count('uint dm_lid [[thread_position_in_threadgroup]]') == 2, 'Entrada incompatível ' + key)
    # Identificador local do grupo inteiro, também quando a largura SIMD mudar.
    # Alterar apenas a função interna. Preservar main0, main0_z, main0_o e as barreiras.
    b = s[:w[0].start()] + '    if (prag_lid == 0u) ' + w[0][1] + s[w[0].end():]
    b = b.replace('void dm_stage_body(', 'void dm_stage_body(uint prag_lid, ')
    b = b.replace(call, call.replace('dm_stage_body(', 'dm_stage_body(dm_lid, '))
    check(b.count('prag_lid') == 2 and b.count('dm_stage_body(dm_lid, ') == 2, key)
    return b.encode(), dict(word=word, line=s.count('\n', 0, w[0].start()) + 1,
                            spill=bool(r.get('mesh_spill')), threads=32)


VIS='26166d37ed56d6bb'
ALPHA='a9c1f9ea0c76a54c'
MAT='4677fd9a4caac3f3'
OTHER={VIS:'761893c984e2eed63277eaddf7d1fcefb6d39c54517a137b0f0e7efb1918ca05',
       ALPHA:'3e5e3a5a2d80a200e9dec036c6e80fed034c355b83a871db1715876ff0761768',
       MAT:'435f7824fac87232b9e7a242eb44056dea351f500aa2fd1657c78598afeded49'}
PARAM='device uint* prag_probe [[buffer(12)]]'
ADD='atomic_fetch_add_explicit((device atomic_uint*)(prag_probe + %d), %s, memory_order_relaxed)'

# The first loop scatters clip XYW into shared storage. The next phase
# gathers three arbitrary vertices to choose the sign of the determinant.
# A fence inside the conditional reader cannot rendezvous the writers.
WINDING={
    '5aab38bb5ba67ef7': ('_886','_74[int(_1476)] = as_type<uint>(_1460);','_1828','_1834','_1836'),
    '28ef097c07ceb429': ('_876','_72[int(_1466)] = as_type<uint>(_1450);','_1818','_1824','_1826')
}

def sync_winding(s,key):
    loop,last,det,filtered,negative=WINDING[key]
    end='    } while ('+loop+');'
    sign='bool '+negative+' = '+filtered+' < 0.0;'
    check(all(s.count(x)==1 for x in (end,last,sign,'dmsh_tg_fence();')),key)
    check(s.index(last)<s.index(end)<s.index('dmsh_tg_fence();')<s.index(sign),key)
    prefix=s[s.index('void dm_stage_body('):s.index(end)+1+4]
    check(prefix.count('{')-prefix.count('}')==1 and not re.search(r'\breturn\b',prefix),key)
    s=s.replace(end,end+'\n    threadgroup_barrier(mem_flags::mem_threadgroup); // prag_winding')
    s=s.replace('void dm_stage_body(uint prag_lid,','void dm_stage_body(device uint* prag_probe, uint prag_lid,')
    s=s.replace('dm_stage_body(dm_lid,','dm_stage_body(prag_probe, dm_lid,')
    check(s.count('dm_stage_body(prag_probe, dm_lid,')==2,key)
    # Counts only on trace frames. No synchronization in a divergent branch.
    return s.replace(sign,sign+f"""
                if (prag_probe[0]) {{
                    {ADD%(12,'1u')};
                    if ({negative}) {ADD%(13,'1u')};
                    if ({filtered} == 0.0f) {ADD%(14,'1u')};
                    if (!isfinite({det})) {ADD%(15,'1u')};
                }}""")

def instrument(key, raw, refl):
    j=json.loads(refl)
    check(j['key']==key+'_b' and j['chain']==CHAIN and sha(raw)==(EXPECTED|OTHER)[key],key)
    s=raw.decode()
    check('[[buffer(12)]]' not in s and 'prag_probe' not in s, key)
    info=dict(stage=j['stage'])
    if key in EXPECTED:
        b,meta=variant(key,raw,refl)
        info.update(meta)
        if key in WINDING:
            b=sync_winding(b.decode(),key).encode()
            info.update(winding_barrier=True,math='safe')
        s=b.decode()
        s,n=re.subn(r'(\[\[mesh\]\] void main0(?:_z)?\()',r'\1'+PARAM+', ',s)
        check(n==2,key)
        anchor='if (dm_lid == 0u) dm_out.set_primitive_count(np);'
        check(s.count(anchor)==2,key)
        s=s.replace(anchor,anchor+'''
    if (dm_lid == 0u && prag_probe[0]) {
        '''+ADD%(1,'1u')+''';
        '''+ADD%(2,'np')+''';
        if (!np) '''+ADD%(3,'1u')+''';
    }''')
        # Count referenced clip positions only. Output arrays may include unused
        # vertices, which are legitimately zero. Re-read the same stage words
        # as the Metal wrapper, before releasing any per-group scratch slice.
        limit=re.search(r'for \(uint n = dm_lid; n < (\d+)u; n \+= 32u\)',s)
        start=s.index('dm_vertex_t v;')
        block=s[:start].rsplit('uint b = ',1)[1].split(';',1)[0]
        pos=s[start:].split('v.position = ',1)[1].split(';',1)[0]
        check(limit and 'n' in block and 'b' in pos and 'as_type<float>' in pos,key+' vertex layout')
        block=re.sub(r'\bn\b','pv_idx',block)
        def audit_index(match):
            return match[0]+'''
        if (prag_probe[0]) {
            uint pv_idx = '''+match[1]+''';
            if (pv_idx >= '''+limit[1]+'''u) {
                '''+ADD%(16,'1u')+''';
            } else {
                uint b = '''+block+''';
                float4 pv_clip = '''+pos+''';
                if (!all(isfinite(pv_clip))) { '''+ADD%(17,'1u')+'''; }
                else if (all(pv_clip == float4(0.0f))) { '''+ADD%(18,'1u')+'''; }
                else if (pv_clip.w <= 0.0f) { '''+ADD%(19,'1u')+'''; }
                else if (all(abs(pv_clip.xy) <= float2(pv_clip.w))) { '''+ADD%(20,'1u')+'''; }
            }
        }'''
        s,hits=re.subn(r'dm_out\.set_index\(n, ([^;]+)\);',audit_index,s)
        check(hits==2,key+' indices')
        if key in vid.MESH:
            s=vid.mesh(s,key)
            info.update(explicit_cluster_id=True)
        info.update(clip_probe=True,math="safe")
    elif key==VIS:
        check(j['stage']=='cs' and s.count('kernel void main0(')==1,key)
        # One invocation per group. No change to the guest's control flow or loop guards.
        match=re.search(r'uint(3)? (\w+) \[\[thread_(?:position|index)_in_threadgroup\]\]',s)
        lid='all('+match[2]+' == uint3(0u))' if match and match[1] else (match[2] if match else 'prag_lane')+' == 0u'
        args=PARAM+', '+('' if match else 'uint prag_lane [[thread_index_in_threadgroup]], ')
        s=s.replace('kernel void main0(','kernel void main0('+args)
        pos=s.index('{',s.index('kernel void main0('))+1
        s=s[:pos]+'\n    if (prag_probe[0] && '+lid+') '+ADD%(1,'1u')+';\n'+s[pos:]
    else:
        # Capture the actual index *after* clamping, exact sampled red channel,
        # visibility ID, material selector, screen position and sample site.
        check(j['stage']=='ps',key)
        s,n=re.subn(r'(fragment main0_out(?:_u)? main0(?:_u|_early)?\()',r'\1'+PARAM+', ',s)
        check(n==s.count('dm_body_main0(')-1 and n>=2,key)
        s=s.replace('main0_out dm_body_main0(', 'main0_out dm_body_main0(device uint* prag_probe, ')
        s=s.replace('= dm_body_main0(', '= dm_body_main0(prag_probe, ')
        pid,mat,selector=('gl_PrimitiveID','as_type<uint>(_117) >> 8u','as_type<uint>(_117)') if key==ALPHA else ('as_type<uint>(_439)','_449','as_type<uint>(_897)')
        hits=[]
        def record(m):
            line,typ,var,index=m.group(0),m[1],m[2],m[3]
            hits.append(var)
            coords=re.search(r'select\((_[0-9]+), float2',line)
            if key==MAT: check(coords,key)
            uv=coords[1] if key==MAT else 'float2(0.0f)' 
            val=var+('.x' if typ=='float4' else '')
            return line+'''
        if (prag_probe[0] && ((uint(gl_FragCoord.x) & 7u) == 3u) && ((uint(gl_FragCoord.y) & 7u) == 3u)) {
            uint prag_i = '''+ADD%(1,'1u')+''';
            if (prag_i < 512u) {
                device uint* dst = prag_probe + 64u + 10u * prag_i;
                dst[8]=as_type<uint>('''+uv+'''.x); dst[9]=as_type<uint>('''+uv+'''.y);
                dst[0] = uint(gl_FragCoord.x); dst[1] = uint(gl_FragCoord.y);
                dst[2] = '''+pid+'''; dst[3] = '''+mat+''';
                dst[4] = '''+index+'''; dst[5] = as_type<uint>('''+val+''');
                dst[6] = '''+str(len(hits))+'''u; dst[7] = '''+selector+''';
            }
        }'''
        s=re.sub(r'(?m)^ *(float4|float) (_\d+) = .*?dm_pool_mark\([^,]+, (min\(uint\(int\(_\d+\)\), [^\n]+?->n\))\)\]\.sample\(.*?;$',record,s)
        check(len(hits)==(1 if key==ALPHA else 5),str(hits))
        info['sites']=hits
    if key==ALPHA:
        s=vid.typed(s,key)
        info.update(explicit_cluster_id=True)
    if key==MAT:
        s,info["native_gradients"]=pair.gradients(s,key,False)
    return s,info


def material_probe(s):
    # At the material sort, compare scene Z and visibility Z at exactly the
    # guest's read coordinates. Keep all comparisons and returns unchanged.
    check(sha(s.encode())=='5e9eb58b677893f5aacce0cad21f4cf3f806d015f82c5082c2cdfccafd975536','material digest')
    check(s.count('dm_body_main0(')==3 and '[[buffer(12)]]' not in s,'material entry layout')
    s=s.replace('dm_body_main0(constant','dm_body_main0(device uint* prag_probe, constant')
    s=s.replace('dm_body_main0(spvDescriptorSet0,','dm_body_main0(prag_probe, spvDescriptorSet0,')
    for name in ('main0','main0_u'):
        a='fragment '+name+'_out '+name+'(' if name=='main0' else 'fragment main0_out_u main0_u('
        check(s.count(a)==1,a)
        s=s.replace(a,a+PARAM+', ')
    a='bool _219 = _217 || _209;'
    check(s.count(a)==1,'material z compare')
    s=s.replace(a,a+"""
    bool prag_track=prag_probe[0] && ((uint(_147)&3u)==2u) && ((uint(_155)&3u)==2u);
    if (prag_track) {
        uint vx=uint(_147), vy=uint(_155);
        uint az=as_type<uint>(_197), bz=as_type<uint>(_203);
        uint gap=max(az,bz)-min(az,bz);
        uint bin=_217 ? (az==0u?1u:2u) : (_205 ? 3u : (az==0u ? 4u : (gap==1u?5u:(gap<=4u?6u:7u))));
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+12u+bin),1u,memory_order_relaxed);
        if (_219 && !_217 && bz>az)
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+20u),1u,memory_order_relaxed);
        if (_147!=_171 || _155!=_179)
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+21u),1u,memory_order_relaxed);
        if (vx>=448u && vx<960u && vy>=192u && vy<448u) {
            uint tile=((vy-192u)>>5u)*16u+((vx-448u)>>5u);
            uint row=_217?0u:(_205?1u:2u);
            atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+64u+row*128u+tile),1u,memory_order_relaxed);
        }
    }""")
    return s.replace('    out.gl_FragDepth = _1236;',"""    if (prag_track) {
        atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+22u),1u,memory_order_relaxed);
        if (_264) atomic_fetch_add_explicit((device atomic_uint*)(prag_probe+23u),1u,memory_order_relaxed);
    }
    out.gl_FragDepth = _1236;""")


def compile_selected(engine, source, work, app):
    sys.path.insert(0,str(engine/'dm/ios/tools'))
    import ios_metal, instance_clip
    result={}
    target=app/'msl'/('b-'+CHAIN)
    target.mkdir(parents=True,exist_ok=True)
    for k in sorted(set(EXPECTED) | set(OTHER) | pair.KEYS | {vid.OPAQUE,vid.MATERIAL_Z,instance_clip.KEY}):
        raw=(source/(k+'.metal')).read_bytes()
        refl=(source/(k+'.json')).read_bytes()
        if k==instance_clip.KEY:
            code,meta=instance_clip.transform(raw,refl)
        elif k in (vid.OPAQUE,vid.MATERIAL_Z):
            ref=json.loads(refl)
            check(ref['key']==k+'_b' and ref['chain']==CHAIN and ref['stage']=='ps' and
                  ref['entry']=='main0' and 'fragment ' in raw.decode(),k+' shader identity')
            meta=dict(stage='ps',math='safe',reflection_sha256=sha(refl))
            code=raw.decode()
            if k==vid.OPAQUE:
                check(ref.get('entry_u_side') and ref['entry_u']=='main0_u',k+' typed output')
                code=vid.typed(code,k)
                meta.update(explicit_cluster_id=True)
            else:
                code=material_probe(code)
                meta.update(depth_comparison_probe=True)
        else:
            code,meta=(pair.transform if k in pair.KEYS else instrument)(k,raw,refl)
        print('[visibility]',k,meta,flush=True)
        p=work/(k+'_b.metal')
        p.write_text(code)
        lib=target/(k+'_b.metallib')
        check(not lib.exists(),k)
        if k==instance_clip.KEY:
            instance_clip.compile_safe(p,lib)
        elif k in pair.VERTEX or k in EXPECTED or k in pair.UV_MIX or k in (vid.OPAQUE,ALPHA,MAT,vid.MATERIAL_Z,VIS):
            pair.compile_vertex(ios_metal,p,lib)
        else:
            ios_metal.compile(str(p),str(p.with_suffix('.air')),str(lib))
        data=lib.read_bytes()
        check(data[:4]==b'MTLB',k)
        result[str(lib.relative_to(app))]=dict(meta,source_sha256=sha(raw),patched_sha256=sha(p.read_bytes()),sha256=sha(data),size=len(data))
        # NVN loads the typed entry from a different file. The cache's full
        # Mac MSL includes both entry points. Install the identical, signed
        # compilation under both names so none can fall back to the image.
        if k in (vid.OPAQUE,ALPHA,vid.MATERIAL_Z):
            check(json.loads(refl)['entry_u_side'] and
                  ('prag_probe' in code if k==vid.MATERIAL_Z else 'prag44_uint(' in code),k+' missing side')
            side=target/(k+'_bx.metallib')
            check(not side.exists(),k+' side already present')
            side.write_bytes(data)
            result[str(side.relative_to(app))]=dict(result[str(lib.relative_to(app))],typed_side=True)
    return result


def patch_native(engine,once):
    root=engine/'dm/gfx/nvn'
    f=root/'nvn_mtl.m'
    g=root/'nvn_geometry.inc'
    h=root/'hle_nvn.c'
    m=f.read_text()
    geo=g.read_text()
    # Check the sparse journal without ever waiting behind a worker waiting on GPU completion.
    a='int nvn_sparse_notes(uint64_t *seen, uint64_t (*out)[2], int max) {'
    h.write_text(once(h.read_text(),a,'''int prag_indirect_stable(uint64_t seen, uint64_t addr);
int prag_indirect_stable(uint64_t seen, uint64_t addr) {
    if (!addr || addr > UINT64_MAX-8 || pthread_mutex_trylock(&g_vp_mu)) return 0;
    uint64_t end = atomic_load(&g_vp_gen);
    int ok = end >= seen && end-seen <= VNOTE_N;
    for (uint64_t gen=seen; ok && gen<end;) {
        ++gen;
        ok = g_vnote[gen%VNOTE_N].gen == gen &&
             !(g_vnote[gen%VNOTE_N].lo < addr+8 && addr < g_vnote[gen%VNOTE_N].hi);
    }
    pthread_mutex_unlock(&g_vp_mu);
    return ok && end == atomic_load(&g_vp_gen);
}
'''+a))
    def edit(a,b):
        nonlocal m
        m=once(m,a,b)
    cond='('+' || '.join('!strcmp(ms->key,"'+k+'_b")' for k in EXPECTED)+')'
    old='(!strcmp(ms->key,"5aab38bb5ba67ef7_b") || !strcmp(ms->key,"765e6d9d2588ce70_b"))'
    check(geo.count(old)==2,'mesh archive anchors')
    geo=geo.replace(old,cond)
    a='!strcmp(cs->key,"251426e9d44fd558_b")'
    import instance_clip
    edit(a,'!strcmp(cs->key,"'+instance_clip.KEY+'_b") || !strcmp(cs->key,"'+VIS+'_b") || '+a)
    a='[path.lastPathComponent isEqualToString:@"251426e9d44fd558_b.metallib"]'
    edit(a,' || '.join('[path.lastPathComponent isEqualToString:@"'+k+'_b.metallib"]' for k in sorted(set(EXPECTED) | set(OTHER) | pair.KEYS | {instance_clip.KEY}))+' || '+a)
    edit('POST_LOOP_HIT = 6 };','POST_LOOP_HIT = 6, POST_PRAG_VIS = 7 };')
    a='static void post_run(post_rec *r, uint64_t c0, uint64_t c1) {'
    edit(a,'static void pv_complete(volatile uint32_t *,uint32_t);\n'+a)
    a='else if (ops[i].kind == POST_LOOP_HIT)'
    edit(a,'else if (ops[i].kind == POST_PRAG_VIS) pv_complete(ops[i].val,ops[i].mode);\n        '+a)
    edit('g_post[i].kind == POST_LOOP_HIT) continue;', 'g_post[i].kind == POST_LOOP_HIT || g_post[i].kind == POST_PRAG_VIS) continue;')
    a='static inline __attribute__((always_inline)) int encode_args('
    keys=' || '.join('!strcmp(key,"'+k+'_b")' for k in sorted(pair.FRAGMENT))
    trace=Path(__file__).with_name('visibility_trace.inc').read_text()
    edit(a,once(trace,'PV_PAIRED_FRAGMENT',keys)+'\n'+a)
    a='    if ((id)g_enc == (id)en) encode_args((id<MTLCommandEncoder>)(id)en, pr->sh[1], 1, 0);'
    edit(a,a+'\n    if ((id)g_enc == (id)en) pv_fragment((id<MTL4RenderCommandEncoder>)en,pr->sh[1]->key,di ? di->ind : 0);')
    a='    if (g_enc == en && pr->sh[1] && !S.rast_discard) encode_args(en, pr->sh[1], 1, 0);'
    edit(a,a+'''
    if (g_enc == en && pr->sh[1] && !S.rast_discard)
        pv_fragment((id<MTL4RenderCommandEncoder>)en,pr->sh[1]->key,di ? di->ind : 0);''')
    a='            if (passdump()) PD("W %llu st%d reg%d tid=%d'
    edit(a,'''            if (nvn_stage==5 && reg==0 && real && !strcmp(sh->key,"26166d37ed56d6bb_b")) pv_image=t;
'''+a)
    edit('    encode_args(nil, cs, 5, 0);','''    pv_image=nil;
    encode_args(nil, cs, 5, 0);''')
    a='    if (cs->rf.loop_sites) enc_c_args(ce, loop_state(cs), DMSH_LOOP_SLOT);'
    edit(a,a+'''
    id<MTLBuffer> pv_buf=nil;
    arena_at pv_at={0};
    uint32_t *pv_words=NULL;
    if (!strcmp(cs->key,"5318516d206dba46_b")) {
        arena_at inst=pv_new(9,cs->key,PV_INSTANCE_BYTES,&pv_buf);
        enc_c_args(ce,inst.gpu,12);
    }
    if (!strcmp(cs->key,"251426e9d44fd558_b") || !strcmp(cs->key,"8c48c7ffd257c63d_b")) {
        // Independent from the indirect dispatch snapshot and visibility image.
        // Bind on every dispatch, including frames with telemetry disabled.
        arena_at hz=pv_new(7,cs->key,PV_INSTANCE_BYTES,&pv_buf);
        enc_c_args(ce,hz.gpu,12);
    }
    if (!strcmp(cs->key,"26166d37ed56d6bb_b")) {
        int valid=pv_image && pv_image.textureType==MTLTextureType2D && pv_image.sampleCount==1 &&
            pv_image.pixelFormat==MTLPixelFormatRG32Uint && pv_image.width>=PV_X+PV_W && pv_image.height>=PV_Y+PV_H;
        pv_at=pv_new(3,cs->key,valid ? 2*PV_SIZE : 0,&pv_buf);
        enc_c_args(ce,pv_at.gpu,12);
        pv_words=(uint32_t *)pv_at.cpu;
        pv_words[4]=valid && pv_words[0];
        pv_words[8]=dp->x; pv_words[9]=dp->y; pv_words[10]=dp->z;
        if(pv_words[4]) pv_blit(ce,pv_image,pv_buf,pv_at.off+256);
    }''')
    a='        enc_c_dispatch_indirect(ce, snap.gpuAddress + so, MTLSizeMake(tg[0], tg[1], tg[2]));'
    edit(a,'''        if (pv_words && pv_words[0]) {
            [ce barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageBlit visibilityOptions:av];
            [ce copyFromBuffer:snap sourceOffset:so toBuffer:pv_buf destinationOffset:pv_at.off+32 size:12];
            [ce barrierAfterEncoderStages:MTLStageBlit beforeEncoderStages:MTLStageDispatch visibilityOptions:av];
        }
'''+a)
    # Host must never inspect shader output before GPU completion.
    edit('    bufsnap_after(cs, ce);','''    if(pv_words && pv_words[4]) pv_blit(ce,pv_image,pv_buf,pv_at.off+256+PV_SIZE);
    pv_image=nil;
    bufsnap_after(cs, ce);''')
    edit('uint64_t ind, cnt, out, tag; } mdx_ent;', 'uint64_t ind, cnt, out, tag; uintptr_t record_cpu; } mdx_ent;')
    edit('(mdx_ent){(IND), (CNT), 0, g_mdx_tag}', '(mdx_ent){(IND), (CNT), 0, g_mdx_tag, 0}')
    edit('static uint64_t prag_mdx_sparse_gen;', '''extern int prag_indirect_stable(uint64_t, uint64_t);
static int pv_one_record;
static uint64_t prag_mdx_sparse_gen;''')
    a='    if (g_mdx_ep != g_mdx_epoch || g_mdx_sub != g_sub_serial || (TARGET_OS_IPHONE && prag_mdx_sparse_gen != nvn_sparse_gen())) return 0;'
    edit(a,'''    if (g_mdx_ep != g_mdx_epoch || g_mdx_sub != g_sub_serial) return 0;
    if (TARGET_OS_IPHONE && prag_mdx_sparse_gen != nvn_sparse_gen()) {
        const mdx_ent *old=mdx_slot(ind,cnt);
        if (ind!=cnt || old->tag!=g_mdx_tag || !old->record_cpu || !old->out ||
            !prag_indirect_stable(prag_mdx_sparse_gen,ind)) return 0;
        static unsigned kept; ++kept;
        if(!(kept&(kept-1))) MLOG("[prag-vis] unrelated sparse change, preserved %u indirect snapshots",kept);
    }''')
    a='    if (g_mdx_range && (dw || di)) {'
    edit(a,'''    if (pv_one_record && dw && dw->prim==DM_PRIM_MESH_TASKS) {
        // Ignore lookahead on retry. Only translate the affected 8-byte record.
    } else if (g_mdx_range && (dw || di)) {''')
    a='        e->out = og + 48 * (uint64_t)k;'
    edit(a,'''        if (!q[k].words) e->record_cpu=(uintptr_t)ab.contents+ao+(size_t)nj*sizeof(mjob)+48u*(size_t)k;
'''+a)
    a='        if (TARGET_OS_IPHONE && !ind && prag_mdx_sparse_gen != nvn_sparse_gen()) {'
    geo=once(geo,a,'''        for (unsigned attempt=0; TARGET_OS_IPHONE && !ind && attempt<2; ++attempt) {
            pv_one_record=1;''')
    a='            static uint64_t recovered, failed;'
    geo=once(geo,a,'            pv_one_record=0;\n'+a)
    a='        ind_rec = ind + 32;'
    geo=once(geo,a,'''        if (pv_sample()) {
            const mdx_ent *entry=mdx_slot(dw->ind,dw->ind);
            if (entry->tag==g_mdx_tag && entry->out==ind && entry->record_cpu) {
                id<MTLBuffer> probe=nil;
                arena_at at=pv_new(4,ms->key,0,&probe);
                memcpy(at.cpu+32,&entry->record_cpu,sizeof(uintptr_t));
            }
        }
'''+a)
    a='    if (g_mtk.ind) za_check(g_mtk.ind, "indirect mesh draw record", -1);'
    geo=once(geo,a,'''    if ('''+cond+''') {
        id<MTLBuffer> pb=nil;
        arena_at at=pv_new(1,ms->key,0,&pb);
        enc_r_vbuf(en,12,at.gpu);
    }
'''+a)
    a='[path.lastPathComponent isEqualToString:@"a9c1f9ea0c76a54c_b.metallib"]'
    edit(a,a+' || '+' || '.join('[path.lastPathComponent isEqualToString:@"'+key+'.metallib"]'
        for key in [vid.OPAQUE+'_b',vid.OPAQUE+'_bx',vid.MATERIAL_Z+'_b',vid.MATERIAL_Z+'_bx',ALPHA+'_bx']))
    geo=vid.patch_geo(geo,once)
    g.write_text(geo)
    # A small, fully mapped sparse resource may otherwise be represented by
    # just its coarsest level until feedback, even on a mesh path without marks.
    anchor='static uint64_t pool_entry(int samp,'
    edit(anchor,"""static int prag_mapped_material(const tex_t *t, int dtt) {
#if TARGET_OS_IPHONE
        static uint64_t frame=~0ull, spent, total, accepted;
        static int enabled;
        const uint64_t n=t->L.size;
        if (!n || n>(512ull<<10) || total+n>(256ull<<20) ||
            dtt!=MTLTextureType2D || t->d.target!=NVN_TEXTURE_TARGET_2D ||
            !fmt_compressed(t->d.format) || !t->mem || !t->pool) return 0;
        uint64_t f=atomic_load(&g_cur_frame);
        if (frame!=f) {
            frame=f; spent=0;
            uint64_t ws=g_dev.recommendedMaxWorkingSetSize;
            enabled=ws && g_dev.currentAllocatedSize < (ws/100)*70 &&
                    warm_avail_bytes() >= (1536ull<<20);
        }
        if (!enabled || spent+n>(8ull<<20) || !nvn_sparse_mapped(t->pool,(uint64_t)(uintptr_t)t->mem,n)) return 0;
        spent+=n; total+=n; accepted++;
        if (!(accepted & (accepted-1))) MLOG("[prag-mapped] frame %llu admitted %llu bytes %llu",
            (unsigned long long)f,(unsigned long long)accepted,(unsigned long long)total);
        return 1;
#else
        return 0;
#endif
    }
    """+anchor)
    anchor='&& !PE_SHARED()) { ++*left; *left_req += pool_seen(id_); return pool_stand(id_, dtt); }'
    edit(anchor,'&& !PE_SHARED() && !(sparse && !r->retired && !r->evicted && !pool_seen(id_) && prag_mapped_material(&r->t,dtt))) { ++*left; *left_req += pool_seen(id_); return pool_stand(id_, dtt); }')
    # Use the exact range on both sides of the queue. The pool-wide virtual
    # test cannot see writes through a mapped physical page. Recheck on replay
    # because a mapping can change after capture, including for a cached slot.
    a='int nvn_sparse_alias(uint64_t lo, uint64_t hi);\n'
    edit(a,a+"""
static int prag_snapshot_alias(uint64_t addr, uint64_t len, unsigned kind) {
    if (!len || !TARGET_OS_IPHONE) return 0;
    if (len <= UINT64_MAX-addr && !nvn_sparse_read_alias(addr,addr+len)) return 0;
    static _Atomic unsigned counts[7];
    unsigned n=atomic_fetch_add_explicit(&counts[kind],1u,memory_order_relaxed)+1u;
    if (!(n&(n-1))) MLOG("[prag-snapshot] path=%u bypass=%u addr=%#llx bytes=%llu",
        kind,n,(unsigned long long)addr,(unsigned long long)len);
    return 1;
}
""")
    for idx,slab in enumerate(('ubq','sbq')):
        a='    '+slab+'_slab *s = t->cur_slab;'
        edit(a,'    if (prag_snapshot_alias(addr,copy_len,'+str(idx)+')) return;\n'+a)
    a='    if ((t->pflags & NVN_MEMORY_POOL_FLAGS_CPU_NO_ACCESS) || bytes > t->phi - addr || t->plo_sparse) return;'
    edit(a,a+'\n    if (prag_snapshot_alias(addr,bytes,2)) return;')
    a='if (need_len > s->len) return NULL;'
    edit(a,a+'\n            if (prag_snapshot_alias(addr,s->copy_len,3)) return NULL;')
    a='if (size > s->len || size > s->copy_len) return NULL;'
    edit(a,a+'\n        if (prag_snapshot_alias(addr,size,4)) return NULL;')
    a='if (e->addr != c->src || e->len != (uint64_t)bytes) return 0;'
    edit(a,a+'\n    if (prag_snapshot_alias(e->addr,bytes,5)) return 0;')
    a='nvn_sparse_alias(addr, addr + copy_len) || !nvn_host_readable(addr, copy_len)'
    edit(a,'(TARGET_OS_IPHONE ? prag_snapshot_alias(addr,copy_len,6) : nvn_sparse_alias(addr,addr+copy_len)) || !nvn_host_readable(addr, copy_len)')
    # Re-resolve the two packed half2 inputs rather than reusing a slot from
    # a prior indirect draw. Preserve the normal conversion and bias paths.
    a='        int bad = bind_vbufs_(en, vertex, g_geo_vrange ? g_geo_vrange : dw, g_geo_vrange ? NULL : di, vbuf_bias);'
    sig='static int bind_vbufs_(__unsafe_unretained id<MTL4RenderCommandEncoder> en, const nvn_refl *rf, const p_draw *dw, const p_draw_idx *di, unsigned bias) {'
    edit(sig,sig.replace('unsigned bias)', 'unsigned bias, int refresh)')+"""
    if (refresh) {
        g_vbuf_dirty=0xffffu;
        g_vt_stride_valid=0;
    }""")
    edit('return bind_vbufs_(en, rf, dw, di, 0);','return bind_vbufs_(en, rf, dw, di, 0, 0);')
    edit(a,a.replace('vbuf_bias);','vbuf_bias, pr->sh[0] && !strcmp(pr->sh[0]->key,"4b3a90969d075ca2_b"));'))
    edit('int rng = g_vbuf_cache && pc_tp() == g_pc_rep_tp;\n    if (__builtin_expect(gen != g_vbuf_clean_pgen',
         'int rng = !refresh && g_vbuf_cache && pc_tp() == g_pc_rep_tp;\n    if (__builtin_expect(gen != g_vbuf_clean_pgen')
    edit('if (g_vbuf_cache && m->addr == addr && m->size == size && m->gen == gen)',
         'if (!refresh && g_vbuf_cache && m->addr == addr && m->size == size && m->gen == gen)')
    anchor='static void sub_copy(uint64_t src, uint64_t dst, uint64_t n, int replay) {'
    edit(anchor,Path(__file__).with_name('prag_writers.inc').read_text()+'\n'+anchor+'\n    pv_record(dst,n,src,"copy");')
    for a,name in [('void mtl_sub_fill(uint64_t dst, uint64_t n, uint32_t value) {','fill'),
                   ('void mtl_sub_update(const void *data, uint64_t dst, uint64_t n) {','update')]:
        edit(a,a+'\n    pv_record(dst,n,0,"'+name+'");')
    for span in ['MIN(wlen, room)','sparse ? sparse : MIN(sbw_len(u->size, mb, mo), room)']:
        a='sbw_note(u->addr, '+span+', SBW_GPU);'
        edit(a,'{ pv_record(u->addr,'+span+',0,sh->key); '+a+' }')
    a='    if (g_enc == en && pr->sh[1] && !S.rast_discard) encode_args(en, pr->sh[1], 1, 0);'
    edit(a,a+"""
    if (g_enc==en && pr->sh[0] && !strcmp(pr->sh[0]->key,"4b3a90969d075ca2_b"))
        pv_vertex((id<MTL4RenderCommandEncoder>)en,pr->sh[1]?pr->sh[1]->key:NULL,di?di->ind:0);""")
    # A lookup in the last 4 MiB segment of an NVNbuffer can use that
    # segment alone. Never publish its GPU address for the earlier segments.
    a='if (has_buf) { *pc_lo = want_lo; *pc_hi = want_hi; *pc_reach = REACH_END; }'
    edit(a,'''if (has_buf) {
                        uintptr_t first = MAX(want_lo, g_pools[bi].lo);
                        if (first > want_lo) {
                            static _Atomic uint64_t clipped;
                            uint64_t tick = atomic_fetch_add_explicit(&clipped, 1, memory_order_relaxed) + 1;
                            if (tick <= 12 || !(tick & (tick-1)))
                                MLOG("[prag-pool41] split=%llu query=%llx guest=%llx..%llx metal_start=%llx",
                                    (unsigned long long)tick,(unsigned long long)addr,(unsigned long long)want_lo,
                                    (unsigned long long)want_hi,(unsigned long long)first);
                        }
                        *pc_lo = first; *pc_hi = want_hi; *pc_reach = REACH_END;
                    }''')
    a='    pc_ent c = {lo, hi, g_pools[i].base, g_pools[i].buf, g_pools[i].gpu, g_pools[i].blen, vgen, end, reach};'
    edit(a,'''    // Check every producer, including resident multi-segment spans.
    // Large chunks can serve reads past hi, but never past end or blen.
    const pool_ent *owner = &g_pools[i];
    if (!owner->blen || owner->blen > UINTPTR_MAX - owner->base) return;
    uintptr_t stop = MIN(owner->end, owner->base + owner->blen);
    lo = MAX(lo, MAX(owner->lo, owner->base));
    hi = MIN(hi, MIN(owner->hi, stop));
    end = MIN(end, stop);
    if (addr < lo || addr >= hi || addr >= end) return;
'''+a)
    a='static inline int pc_holds(const pc_ent *c, uint64_t addr, uint64_t len) {'
    edit(a,a+'''
    // Used by the general lookup, vertex/index, CBUF and storage caches.
    // Validate before subtracting the base or forming any GPU address.
    if (addr < c->base || addr < c->lo || addr >= c->hi || addr >= c->end) return 0;
    uint64_t offset = addr - c->base;
    if (offset >= c->blen) return 0;
    if (len != MTL_LEN_UNKNOWN && len > c->blen - offset) return 0;
    // An explicit-size span is not proof of the remaining NVNbuffer
    // length at another address. Re-resolve virtual open-ended reads.
    if (len == MTL_LEN_UNKNOWN && c->vbuf_gen) return 0;''')
    # SBLEN permits negative offsets. A suffix alone would silently return
    # zero for a valid earlier page even with the cache bounds fixed.
    a='            if (want_hi <= g_pools[bi].hi) {'
    edit(a,'''            if (has_buf && want_lo < g_pools[bi].lo && want_hi <= g_pools[bi].hi) {
                static _Atomic uint64_t spans;
                uint64_t seq = atomic_fetch_add_explicit(&spans,1,memory_order_relaxed)+1;
                if (seq <= 16 || !(seq & (seq-1)))
                    MLOG("[prag-span42] full=%llu use=%s query=%llx lo=%llx hi=%llx prefix=%llu",
                        (unsigned long long)seq,why ? why : "generic",(unsigned long long)addr,
                        (unsigned long long)want_lo,(unsigned long long)want_hi,
                        (unsigned long long)(g_pools[bi].lo-want_lo));
                return vspan_get_locked(want_lo,want_hi);
            }
'''+a)
    # Track the same pre-binding range the storage shader can access.
    a='uint64_t before; sbw_note(addr, prag_guest_span(addr, blen, mo, &before), SBW_GPU);'
    check(m.count(a)==2,'storage write bounds')
    m=m.replace(a,'''uint64_t before, room42=prag_guest_span(addr,blen,mo,&before);
                uint64_t lo42,hi42; uint32_t flags42;
                if (before<=addr && room42<=UINT64_MAX-before && mtl_pool_span_flags(addr,&lo42,&hi42,&flags42) && (flags42 & NVN_MEMORY_POOL_FLAGS_VIRTUAL))
                    sbw_note(addr-before,before+room42,SBW_GPU);
                else sbw_note(addr,room42,SBW_GPU);''')
    import mesh_stream
    f.write_text(mesh_stream.patch(root,m,once))
