"""Main-view instance compaction and homogeneous bounds for RE visibility.

The original instance pass owns counters 0/1/4 (input, front, deferred).
Only #1667 feeds this pair of lists. We still evaluate the original projection
for LOD and differential telemetry. Surviving objects enter the *front* once,
including previous-depth failures. Cluster-level occlusion and its retest
remain available. #1595 has no newly deferred instances to consume.
"""
import hashlib
import json
import re
from prag_hiz import CHAIN, FIRST, require, replace_once

KEY='5318516d206dba46'
SOURCE='d8a42b9d3d1873d64aea6b0398120773a2e90ab60396df12d3d88e989093c452'
REF='f4a8c131adc9f87d97f89fa0ae2a6b389fe0d24f4e59e8f7050b931f2dd3cabb'
PARENT='7a235bd48ac40f63dab5ff931afdcb1e3116f8e271c457e51890c8842b60c327'
# An AND of per-corner outside codes is a separating-plane test. Do not
# divide by W. The two Z conventions share the conservative interval [-W,W].
# A box straddling W=0 may cover pixels outside its projected corner extrema.
# See zeux.io/2023/01/12/approximate-projected-bounds/ and REAC 2025 p.39.
HELPERS=r"""
static inline float prag47_rcp(float w) {
    // The legacy projected bounds are still needed for LOD. Do not feed
    // +/-infinity into the integer size tests at the eye plane.
    return abs(w)<1.0e-7f ? (w<0.0f ? -1.0e7f:1.0e7f) : 1.0f/w;
}
static inline uint prag47_out(float x,float y,float z,float w) {
    float pad=0.00001f*max(1.0f,abs(w));
    float t=w+pad;
    return uint(x < -t) | (uint(x > t)<<1u) | (uint(y < -t)<<2u) |
           (uint(y > t)<<3u) | (uint(z < -t)<<4u) | (uint(z > t)<<5u) |
           (uint(w < -pad)<<6u);
}
static inline void prag47_add(device uint *p,uint i,uint value) {
    atomic_fetch_add_explicit((device atomic_uint*)(p+i),value,memory_order_relaxed);
}
static inline uint prag47_size(uint a,uint b) { return b>a ? b-a : 0u; }
static inline uint prag47_bin(float x) {
    return isfinite(x) ? uint(min(255.0f,max(0.0f,127.5f*(1.0f+x)))) : 0u;
}
"""
# REAC 2025 p.11, verified against the offsets consumed by #1684: the
# lodMeshletsOffset points to a count and then a uint index per cluster.
# The offset itself can be valid while the count lies in a different mapping.
# Use a *fresh* lookup of the count and every span of the directory. An
# invalid candidate never licenses reading the preceding/following page.
RESIDENT=r"""
static inline uint prag48_list(device _36& map, uint low, uint high, uint bytes,
                               uint off, thread uint &failed) {
    failed=0u;
    if (!off || (off&3u)!=0u || bytes<8u || off>bytes-8u || (low&3u)) return 29u;
    ulong start=as_type<ulong>(uint2(low,high));
    if (start+ulong(bytes)<start) return 29u;
    ulong at=start+ulong(off);
    ulong end=at+4ul;
    for (uint k=0u;k<8192u;++k) {
        failed=uint(at-start);
        int row=dmsh_raw_find(int(uint(at)),int(uint(at>>32)),map);
        if (row<=0 || row>=8192) return 26u;
        uint ix=8u*uint(row);
        ulong limit=as_type<ulong>(uint2(map._m0[ix+2u],map._m0[ix+3u]));
        if (limit<at+4ul) return 26u;
        if (!k) {
            ulong delta=as_type<ulong>(uint2(map._m0[ix+4u],map._m0[ix+5u]));
            uint count=*(reinterpret_cast<device uint*>(at+delta));
            if (!count) return 27u;
            if (count>(bytes-off-4u)/4u) return 29u;
            end+=4ul*ulong(count);
        }
        if (limit>=end) return 0u;
        at=limit;
    }
    return 26u;
}
"""
# The per-thread raw address lookup cache and dm_loop_state are unchanged.
# Reserve each candidate directly. Do not shuffle a cursor through an
# inactive lane or make a second ballot inside a leader-only block.
BEGIN=r"""
    device uint* p47_jobs=(*spvDescriptorSet0.cp_s0)._m0;
    uint4 p47_c=(*spvDescriptorSet0.cp_c27)._m0[0];
    uint4 p47_i=(*spvDescriptorSet0.cp_c27)._m0[1];
    uint4 p47_m=(*spvDescriptorSet0.cp_c27)._m0[2];
    uint4 p47_o=(*spvDescriptorSet0.cp_c27)._m0[3];
    bool p47_trace=prag_hz[0]!=0u;
    if (prag47_size(p47_c.x,p47_c.y)<5u) {
        if (p47_trace) prag47_add(prag_hz,10u,1u);
        return;
    }
    uint p47_n=as_type<uint>((*spvDescriptorSet0.cp_c24)._m0[0].x);
    uint p47_safe=min(0x1000000u,min(p47_n,prag47_size(p47_i.x,p47_i.y)/20u));
    uint p47_capacity=min(p47_n,min(262144u,prag47_size(p47_o.x,p47_o.y)));
    if (p47_trace) {
        atomic_fetch_max_explicit((device atomic_uint*)(prag_hz+1u),p47_n,memory_order_relaxed);
        atomic_fetch_max_explicit((device atomic_uint*)(prag_hz+2u),p47_safe,memory_order_relaxed);
    }
    do {
        uint _210=atomic_fetch_add_explicit((device atomic_uint*)p47_jobs,1u,memory_order_relaxed);
        if (_210>=p47_safe) break;
        if (p47_trace) prag47_add(prag_hz,3u,1u);
        uint _212=0u; int _214=0; int _216=0;
        uint _67=0u,_69=0u,_71=0u,_73=0u,_75=0u,_77=0u;
"""
# The min requested LOD is feedback to the streaming system. The *resident*
# LOD used for rendering is separately clamped by the guest (_3246).
END=r"""
        uint p47_model=as_type<uint>(_470);
        uint p47_want=isfinite(_3236) ? uint(max(0.0f,trunc(_3236))) : 0u;
        float p47_level=as_type<float>(_3246);
        uint p47_lod=isfinite(p47_level) ? uint(max(0.0f,trunc(p47_level))) : uint(_1120);
        // Preserve the requested LOD for streaming. Prefer the nearest
        // available coarser level, then try finer levels within the guest's
        // resident interval. If no alternative is safe, keep guest routing.
        uint p47_best=p47_lod;
        bool p48_found=false;
        for (uint d=0u;d<8u && !p48_found;++d) {
            for (uint side=0u;side<2u;++side) {
                if (side && (!d || d>p47_lod)) continue;
                uint l=side ? p47_lod-d:p47_lod+d;
                if (l<uint(_1120) || l>=uint(_1118)) continue;
                uint off=uint(_98(int(_67),int(_69),_652,int(_71),int(_73),int(_75),int(_77),int(32u+4u*l)));
                uint failed=0u;
                uint result=prag48_list((*spvDescriptorSet0.cp_s4),uint(_638),uint(_642),_612,off,failed);
                if (!result) { p47_best=l; p48_found=true; break; }
                if (!d) {
                    if (p47_trace) prag47_add(prag_hz,result,1u);
                    if (_210<prag_hz[63] && p48_reason==1u) {
                        device uint *r=prag_hz+4160u+8u*_210;
                        r[0]=result; r[7]=failed;
                    }
                }
            }
        }
        if (p47_trace && !p48_found) { prag47_add(prag_hz,17u,1u); prag47_add(prag_hz,31u,1u); }
        if (p47_trace && p47_best!=p47_lod) { prag47_add(prag_hz,18u,1u); prag47_add(prag_hz,30u,1u); }
        uint p47_packed=(p47_best<<24u)|_264;
        if (p47_model<prag47_size(p47_m.z,p47_m.w)) {
            atomic_fetch_min_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s5)._m0[p47_model],p47_want,memory_order_relaxed);
        } else if (p47_trace) prag47_add(prag_hz,11u,1u);
        uint p47_slot=atomic_fetch_add_explicit((device atomic_uint*)(p47_jobs+1u),1u,memory_order_relaxed);
        if (p47_slot<p47_capacity) {
            (*spvDescriptorSet0.cp_s6)._m0[p47_slot]=p47_packed;
            if (p47_trace) {
                prag47_add(prag_hz,12u,1u);
                prag47_add(prag_hz,13u,p47_packed);
                if (p47_slot<1024u) {
                    device uint *pr=prag_hz+64u+4u*p47_slot;
                    pr[0]=p47_packed; pr[1]=p47_model;
                    pr[2]=prag47_bin(as_type<float>(_1644)) | (prag47_bin(as_type<float>(_1666))<<8u)
                        | (prag47_bin(as_type<float>(_1656))<<16u) | (prag47_bin(as_type<float>(_1678))<<24u);
                    pr[3]=uint(p47_near)*4u + (p47_old<0 ? 3u : uint(p47_old));
                }
            }
        } else {
            atomic_fetch_min_explicit((device atomic_uint*)(p47_jobs+1u),p47_capacity,memory_order_relaxed);
            if (p47_trace) prag47_add(prag_hz,10u,1u);
        }
                    }
                }
            }
        }
    } while (dm_lg_go(dm_lg,dm_loop,7u));
}
"""

def digest(b):
    return hashlib.sha256(b).hexdigest()


def corners(s,first,rest,anchor,anchor2):
    for w in (first[3],rest[3]):
        s=replace_once(s,f'1.0 / _{w};',f'prag47_rcp(_{w});')
    x,y,z,w=first
    s=replace_once(s,anchor,anchor+f"""
        uint p47_planes=prag47_out(_{x},_{y},_{z},_{w});
        float p47_minw=_{w};
        float p47_maxw=_{w};
        bool p47_finite=isfinite(_{x}) && isfinite(_{y}) && isfinite(_{z}) && isfinite(_{w});""")
    x,y,z,w=rest
    return replace_once(s,anchor2,anchor2+f"""
        p47_planes &= prag47_out(_{x},_{y},_{z},_{w});
        p47_minw=min(p47_minw,_{w});
        p47_maxw=max(p47_maxw,_{w});
        p47_finite=p47_finite && isfinite(_{x}) && isfinite(_{y}) && isfinite(_{z}) && isfinite(_{w});""")


def transform(raw,refl):
    r=json.loads(refl)
    require(digest(raw)==SOURCE and digest(refl)==REF and
            (r['key'],r['chain'],r['stage'],r['entry'],r['threadgroup_size'])==
            (KEY+'_b',CHAIN,'cs','main0',[64,1,1]),'instance shader identity')
    s=raw.decode()
    require('[[buffer(12)]]' not in s and s.count('dm_loop_site ')==7,'instance ABI')
    a=s.index('kernel void main0(')
    # Keep original resource declarations (including the gmem map) and raw
    # load functions. New scalar body has no dependency on subgroup width.
    head=s[:a]+HELPERS+RESIDENT+s[a:s.index('    uint4 gl_SubgroupLtMask',a)]
    head=replace_once(head,'uint gl_SubgroupInvocationID [[thread_index_in_simdgroup]]','device uint* prag_hz [[buffer(12)]]')
    body=(s[s.index('    bool _2114 = false;',a):s.index('    float _105 =',a)] +
          s[s.index('    int _218 = 0;',a):s.index('    int _4170;',a)] +
          s[s.index('        uint _264 = _210;',a):s.index('                        if (!_3248)',a)])
    # No branch-dependent register value can leak to the next job.
    body=re.sub(r'^(    (?:int|float|uint|bool) _\d+);',r'\1 = 0;',body,flags=re.M)
    body=body[:body.index('bool _336 =')]+'''int _358 = int(1u << uint(_334));
        '''+body[body.index('int _360 ='):]
    body=replace_once(body,'if (!_362)','''if (p47_trace && _362) prag47_add(prag_hz,4u,1u);
        if (!_362)''')
    body=replace_once(body,'if (!(_528 != 0))','''if (p47_trace && _528) prag47_add(prag_hz,7u,1u);
            if (!(_528 != 0))''')
    # A missing header maps to zeros; 0 == popcount(0) is not a valid
    # zero-LOD mesh. In particular, never start the LOD binary search at -1.
    body=replace_once(body,'bool _1174 = !_1128;', '''bool _1174 = !_1128 || !_616 || !_1118 || _1118>8 || !_652;
                uint p48_model=as_type<uint>(_470);
                uint p48_reason=(_532 || p48_model>=prag47_size(p47_i.z,p47_i.w)/4u) ? 19u :
                    !_616 ? 20u : !_652 ? 21u : (!_1118 && !_1052) ? 22u :
                    (_1118<1 || _1118>8) ? 23u : _1122 ? 24u : !_1124 ? 25u : 1u;
                // A distinct ticket owns each report. Never use descriptor 0
                // as the address of an out-of-range model in host feedback.
                if (_210<prag_hz[63]) {
                    device uint *r=prag_hz+4160u+8u*_210;
                    r[0]=p48_reason; r[1]=p48_model; r[2]=uint(_638); r[3]=uint(_642);
                    r[4]=_612; r[5]=_686; r[6]=uint(_1052); r[7]=0u;
                }
                if (p47_trace && _1174) {
                    prag47_add(prag_hz,8u,1u);
                    prag47_add(prag_hz,p48_reason,1u);
                    if (_652 && uint(_652)<80u) prag47_add(prag_hz,32u,1u);
                }''')
    body=corners(body,(1320,1334,1312,1294),(1586,1596,1554,1550),
                 'float _1334 = _1316 + (*spvDescriptorSet0.cp_c3)._m0[3].y;',
                 'float _1596 = _1562 + (*spvDescriptorSet0.cp_c3)._m0[3].y;')
    # First-corner W is absent in the original min-W reductions. Avoid
    # converting unbounded projected coordinates in the Hi-Z scans. When
    # telemetry is off we can skip instance occlusion after computing LOD.
    body=replace_once(body,'bool _2272 = as_type<float>(_1606) < 1.0;', 'bool _2272 = p47_minw < 1.0f;')
    body=replace_once(body,'_2114 = _2272;', '''_2114 = _2272;
        if (!_2114 && !p47_trace) {
            _1720=_2572;
            _1724=2;
            _2114=true;
        }''')
    body=replace_once(body,'int _3156 = _1720;', '''int p47_old=_1724;
        bool p47_near=p47_minw<1.0f && p47_maxw>0.0f && p47_finite && p47_planes==0u;
        if (p47_trace) {
            if (_1724==0) prag47_add(prag_hz,9u,1u);
            if (_1724<0) prag47_add(prag_hz,14u,1u);
            if (p47_near) prag47_add(prag_hz,15u,1u);
        }
        if (p47_near && _1724<0) {
            _1724=2;
            _1720=0; // use the best resident level for a non-projectable box
            if (p47_trace) prag47_add(prag_hz,16u,1u);
        }
        int _3156 = _1720;''')
    out=head+BEGIN+body+END
    kernel=out[out.index('kernel void main0('):]
    require(out.count('{')==out.count('}') and not any(x in kernel for x in
        ('simd_shuffle', 'Subgroup', 'dm_mwa_ballot','0 << _','uint(0) >> uint(_')) and
        kernel.count('.sample(')==4 and kernel.count('dm_lg_go(')==7,'instance kernel structure')
    return out,dict(stage='cs',math='safe',probe_buffer=12,instance_front=True,
                    homogeneous_corners=8,mesh_directory_check=True,gpu_residency_feedback=True,reflection_sha256=REF)


def clusters(key,s):
    if key!=FIRST: return s
    require(digest(s.encode())==PARENT,'primary cluster input')
    s=corners(s,(5121,5103,5101,5097),(5377,5399,5373,5335),
              'float _5121 = _5107 + (*spvDescriptorSet0.cp_c3)._m0[3].x;',
              'float _5399 = _5375 + (*spvDescriptorSet0.cp_c3)._m0[3].y;')
    s=replace_once(s,'bool _5911 = as_type<float>(_5409) < 1.0;',
                      'bool _5911 = p47_minw < 1.0f;')
    # Both the visibility and route registers must agree. Class 2 follows
    # the existing near-camera path; the section mask was already evaluated.
    s=replace_once(s,'int _6513 = _5505;', '''if (p47_finite && !p47_planes && p47_maxw>0.0f && p47_minw<1.0f && _5505<=0) {
                        if (prag_hz[0]) prag47_add(prag_hz,_5505<0?37u:38u,1u);
                        _5505=2;
                        _5507=2;
                    }
                    int _6513 = _5505;''')
    # Revalidate in the consumer even when no alternate level exists.
    # A corrupt directory count must never schedule a multi-billion trip loop.
    s=replace_once(s,'_4209 = uint(_4245);','''bool p48_bounded=(_4199&3)==0 && _3845>=4u &&
                        uint(_4199)<=_3845-4u && uint(_4245)<=(_3845-4u-uint(_4199))/4u;
                    _4209 = p48_bounded ? uint(_4245) : 0u;
                    if (prag_hz[0] && !p48_bounded && !prag_lane) prag47_add(prag_hz,52u,1u);''')
    s=replace_once(s,'uint _4295 = _12448 ? _4247 : 0u;', '''uint _4295 = _12448 ? _4247 : 0u;
            if (prag_hz[0] && prag_lane==0u) {
                prag47_add(prag_hz,39u,as_type<uint>(_3651));
                if (!_4295) prag47_add(prag_hz, !_3849 ? 48u : !_4199 ? 49u :
                    uint(_4199)>=_3845 ? 50u : 51u, 1u);
                if (prag_object<1024u) {
                    device uint *pr=prag_hz+64u+4u*prag_object;
                    pr[0]=as_type<uint>(_3651); pr[1]=_4295;
                }
            }''')
    s=replace_once(s,'bool _6543 = _6539 > (-1);','''bool _6543 = _6539 > (-1);
                    if (prag_hz[0] && prag_object<1024u && _6543)
                        prag47_add(prag_hz,64u+4u*prag_object+(_6513!=0 ? 2u:3u),1u);''')
    return replace_once(s,'kernel void main0(',HELPERS+'\nkernel void main0(')


def compile_safe(p,lib):
    import subprocess
    tool=['xcrun','-sdk','iphoneos']
    air=str(p.with_suffix('.air'))
    subprocess.run(tool+['metal','-std=metal4.0','-c','-O1','-mios-version-min=26.0',
                         '-fmetal-math-mode=safe','-fpreserve-invariance','-fwrapv',str(p),'-o',air],check=True)
    subprocess.run(tool+['metallib',air,'-o',str(lib)],check=True)
