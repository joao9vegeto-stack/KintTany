"""Direct instance traversal for the two audited 32-thread visibility kernels.

No global job ring. Each group holds a single ticket until all its lanes
have walked that instance. The second phase also has a separate linear
retest list, consumed independently. Output counters/layout remain the
guest's. See Capcom, RE ENGINE Meshlet Rendering Pipeline, REAC 2025,
slides 20-25 and 48-49. These transformations are specific to chain 7752ec7001b4.
"""
import hashlib
import re
from prag_hiz import FIRST, SECOND, require, replace_once

# Checked after applying the verified lane-local output changes from run 44.
INPUT = {
    FIRST: 'b32a655f4df855b9e255224ec660c97ea730f2054338381f0d545982d4b61306',
    SECOND: 'c4823b53e7019b1bdc0fad709761120f6ea93e7a39d3fc81806afeebbea39180'
}
DECL = re.compile(r'\b(int|uint|bool|float|uint[234]|float[234]) (_\d+)\b')
VAR = re.compile(r'\b_\d+\b')
ABI = 'uint prag_lane [[thread_index_in_threadgroup]]'


def local_registers(s, block, live):
    """Recover types for function-scoped temporaries left by SSA lowering.

    Only scalar registers in the verified source may be introduced. Local
    texture handles, pointers, arguments, constants and guards stay intact.
    Old loop-carried registers are initialized at the instance boundary,
    not passed between unrelated jobs. Raw pointer cache lives in main0.
    """
    types = {name:typ for typ,name in DECL.findall(s)}
    own = {v for _,v in DECL.findall(block)}
    refs = set(VAR.findall(block)) - own - live
    funcs = set(re.findall(r'\b(_\d+)\(',block))
    refs -= funcs
    require(not refs-set(types),'unknown inputs '+str(refs-set(types)))
    return ''.join(f'        {types[v]} {v} = 0;\n' for v in sorted(refs,key=lambda v:int(v[1:])))


def add(slot, value='1u'):
    return f'atomic_fetch_add_explicit((device atomic_uint*)(prag_hz + {slot}u), {value}, memory_order_relaxed);'


def retest(s):
    # This work list points at individual occluded clusters in reverse order.
    # Do not read lane 31 on a final partial batch. Take one index per live
    # thread and keep the existing position, Hi-Z, material and output logic.
    a=s.index('int _339 = _237;')
    b=s.index('uint _2923 = dm_mwa_ballot(',a)
    body=s[a:b]
    require(body.count('dm_loop_site ')==5 and body.count('{')==body.count('}'),'retest loop')
    return '''
    uint prag_back_count = prag_end > 5u ? (*spvDescriptorSet0.cp_s0)._m0[5] : 0u;
    if (prag_hz[0]) {
        atomic_fetch_max_explicit((device atomic_uint*)(prag_hz + 32u), prag_back_count, memory_order_relaxed);
    }
    if (prag_end > 9u) {
        uint prag_back_steps = 0u;
        do {
            uint prag_back = atomic_fetch_add_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s0)._m0[9], 1u, memory_order_relaxed);
            if (prag_back >= prag_back_count) break;
            if (prag_hz[0]) { '''+add(33)+''' }
            int _237 = int(prag_back);
'''+local_registers(s,body,LIVE|{'_237','_139'})+body+'''
        } while (dm_lg_go(prag_back_steps, dm_loop, 6u) && dm_lg < 262144u);
    }
    threadgroup_barrier(mem_flags::mem_device | mem_flags::mem_threadgroup);
'''


LIVE = {'_'+str(v) for v in range(69,92,2)}
# Local index is equivalent to the original active prefix rank on a full
# 32-thread wave. Group memory makes this independent of SIMD branch masks.
WALK = '''
    threadgroup uint prag_next;
    uint prag_steps = 0u;
    for (;;) {
        if (prag_lane == 0u) {
            uint prag_k = 0xffffffffu;
            if (prag_ok && dm_lg_go(prag_steps, dm_loop, SITEu)) {
                prag_k = atomic_fetch_add_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s0)._m0[prag_cursor], 1u, memory_order_relaxed);
            }
            prag_next = prag_k < prag_total ? prag_k : 0xffffffffu;
        }
        threadgroup_barrier(mem_flags::mem_threadgroup);
        uint prag_object = prag_next;
        threadgroup_barrier(mem_flags::mem_threadgroup);
        if (prag_object == 0xffffffffu) break;
        if (prag_hz[0] && prag_lane == 0u) { VISITED }
'''

def transform(key,s):
    require(hashlib.sha256(s.encode()).hexdigest()==INPUT[key],key+' direct input')
    second=key==SECOND
    before=s[:s.index('    uint4 gl_SubgroupLtMask =',s.index('kernel void main0('))]
    before=replace_once(before,'kernel void main0(','kernel void main0('+ABI+', ')
    require('uint _91 = 0u;' in before and before.count('{')==before.count('}')+1,key)
    low,packed,start,limit,real,valid,loop,idx,site = (
        (139,6797,7447,7449,7401,19217,17,7473,19) if second else
        (134,3643,4293,4295,4247,12448,11,4319,13))
    cursor = '8u' if second else '(as_type<uint>((*spvDescriptorSet0.cp_c1)._m0[0].x) >> 2u)'
    total = 7 if second else 1
    code=before+f'''
    float _{low} = as_type<float>((1u << prag_lane) - 1u);
    uint prag_base = (*spvDescriptorSet0.cp_c27)._m0[0].x;
    uint prag_stop = (*spvDescriptorSet0.cp_c27)._m0[0].y;
    uint prag_end = prag_stop > prag_base ? prag_stop - prag_base : 0u;
    uint prag_cursor = {cursor};
    bool prag_ok = prag_cursor < prag_end && prag_end > {total}u && prag_cursor != {total}u;
    uint prag_count = prag_ok ? (*spvDescriptorSet0.cp_s0)._m0[{total}] : 0u;
    uint prag_total = min(prag_count, 262144u);
    if (prag_hz[0] && prag_lane == 0u) {{
        atomic_fetch_max_explicit((device atomic_uint*)(prag_hz + 23u), prag_count, memory_order_relaxed);
        if (!prag_ok || prag_count != prag_total) {{ {add(30)} }}
        {add(31)}
    }}
'''
    if second:
        code+=retest(s)
    a=s.index(f'int _{packed} = _'+('6425' if second else '3289')+' + (-1);')
    b=s.index(f'uint _{real+2} = uint(int(uint(_{packed}) >> uint(18)));',a)
    c=s.index(f'bool _{start+4} = uint(_{start}) >= _{limit};',b)
    d=s.index('\n            }',s.index('/* dm_loop_site '+str(loop)+': main0 */);',c))+14
    # With subjob=0 the descriptor, LOD and full length are identical for
    # every lane. Do not calculate 32 << shift or the old split-job id.
    head=s[a:b].replace(s[a:s.index(';',a)+1],f'int _{packed} = int(prag_object);')
    valid_line=re.search(r'bool _'+str(valid)+r' = [^;]+;',head)[0]
    head=replace_once(head,valid_line,valid_line+f'''
            if (!_{valid} && prag_hz[0] && prag_lane == 0u) {{ {add(30)} }}''')
    body=s[c:d]
    require(body.count('dm_loop_site ')==6 and body.count('{')==body.count('}') and
            s[b:c].count(f', _{real});')==1 and 'return;' not in head+body,key+' walk')
    body=replace_once(body,f'int _{idx} = _{idx-4};',f'int _{idx} = _{idx-4}; if (prag_hz[0]) {{ {add(27)} }}')
    # A rejection when subjob boundaries have been removed can skip *one*
    # candidate only. Keep walking even if a later section has a different mask.
    body,n=re.subn(r'if \(prag_mask_valid && as_type<uint>\(_\d+\) != 0xa11c0de0u &&\s+uint\(',
                   'if (uint(',body)
    require(n==1,key+' section walk')
    emit_gate='if (!_9243) {' if second else 'if (!_6573) {'
    body=replace_once(body,emit_gate,emit_gate+' if (prag_hz[0]) { '+add(36)+' }')
    # No dependence on the lane that previously processed this object.
    span=f'''
            int _{start} = int(prag_lane);
            uint _{limit} = _{valid} ? _{real} : 0u;
            if (prag_hz[0] && prag_lane == 0u) {{
                {add(26,'_'+str(limit))}
                if (!_{limit}) {{ {add(29)} }}
                {add(35,'prag_object')}
            }}
            '''
    block=head+span+body
    code+=WALK.replace('SITEu',str(site)+'u').replace('VISITED',add(24))
    code+=local_registers(s,block,LIVE|{'_'+str(low)})+'        '+block+'''
        if (prag_hz[0] && prag_lane == 0u) { '''+add(25)+''' }
    }
}
'''
    # Well-defined unsigned shift also for the top bit of the mask word.
    code,n=re.subn(r' = 1 << (_[0-9]+);',r' = int(1u << uint(\1));',code)
    require(n==1,key+' section bit')
    # Keep the trace compatible with older versions, without the old guard.
    code=code.replace(' bool prag_mask_valid = false;', '')
    code=re.sub(r' prag_mask_valid = _[0-9]+;', '', code)
    # Remove dead shifts by negative or out-of-width amounts used to
    # synthesize zero in the translated funnel shift.
    code=re.sub(r'\b0 << _\d+;', '0;', code)
    code=re.sub(r'uint\(int\(uint\(0\) >> uint\(_\d+\)\)\);', '0u;',code)
    kernel=code[code.index('kernel void main0('):]
    ring='cp_s7)' if second else 'cp_s1)'
    require(all(v not in kernel for v in [ring,'dm_mwa_ballot(', 'atomic_compare_exchange',
            'dm_prag_queue_poll(', 'return;','gl_SubgroupLtMask']),key+' ring still live')
    require(code.count('{')==code.count('}') and kernel.count('.sample(')==(8 if second else 4)
            and kernel.count('prag_hz + 17u')==(8 if second else 5),key+' source layout')
    return code
