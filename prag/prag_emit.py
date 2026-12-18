"""Output reservations for the two 32-lane RE visibility queues (chain 7752ec7001b4)."""
import re

from prag_hiz import FIRST, SECOND, MASK, PROBE, require, replace_once

# Only the leaf output counters. Never scalarize input scheduling, stealing,
# the active-worker counter, or the persistent loop's synchronization.
# (first mask, leader mask, broadcast mask, output fetch, destination bucket)
SITES = {
    FIRST: ((6621,6633,6803,17268,0), (6839,6849,7001,17508,1),
            (7037,7049,7201,17747,2), (7233,7243,7395,17977,3),
            (7443,7453,7623,18278,4)),
    SECOND: ((2119,2129,2277,13438,0), (2315,2325,2471,13658,1),
             (2507,2519,2665,13875,2), (2699,2709,2855,14087,3),
             (9269,9283,9425,23115,0), (9461,9471,9615,23333,1),
             (9647,9659,9803,23547,2), (9835,9845,9989,23759,3))
}
# Gate, iterator, next value, exclusive end, mask selector, section mask bounds,
# end-of-body limit check, translated loop backedge.
MASK_ITER = {
    FIRST: (5005,4315,4319,4295,3677,14402,7691,11),
    SECOND: (8169,7469,7473,7449,6831,21165,10077,17)
}
STORES = {FIRST: (18027,18319,18344), SECOND: (14120,14152,14170,23808,23846,23871)}
SINGLE = '(1u << gl_SubgroupInvocationID)'


def count(i):
    return ('atomic_fetch_add_explicit((device atomic_uint*)(prag_hz + '
            +str(i)+'u), 1u, memory_order_relaxed);')


def allocate(s, site):
    # Lower a divergent reservation to independent tickets. With one bit per
    # executing lane, rank=0, each lane is its own leader, and extent=1.
    # Keep the original dynamic address and bounds predicate at the atomic.
    # Leave live-out register assignments, class decisions and counters intact.
    first,leader,tail,result,bucket=site
    a=f'uint _{first} = {MASK};'
    start=s.index(a)
    match=re.search(r'int _'+str(result)+r' = _129\((_[0-9]+), _\d+, _\d+, (_\d+), gl_SubgroupInvocationID\);',s[start:])
    require(match is not None, a)
    old=s[start:start+match.end()]
    require(old.count(MASK)==3 and old.count('atomic_fetch_add_explicit(')==2
            and old.count('spvDescriptorSet0.cp_s0)')==2 and 'dm_loop_site' not in old, a)
    require(len(re.findall(r'\b'+match[2]+r'\b',s))==2, 'shuffle predicate')
    new=old
    for v in (first,leader,tail):
        new=replace_once(new,f'uint _{v} = {MASK};',f'uint _{v} = {SINGLE};')
    # The translated shuffle at the merge now always reads the running lane.
    # Preserve its predicate output (valid because the clamp is 31).
    new=replace_once(new,match[0],f'{match[2]} = -1; int _{result} = {match[1]};')
    gate=re.search(r'if \((_[0-9]+)\)\s*\{\s*uint _\d+ = atomic_fetch_add_explicit',old)[1]
    needle=f'if ({gate})'
    new=replace_once(new,needle,f'if (prag_hz[0]) {{ if ({gate}) {{ {count(12+bucket)} }} else {{ {count(17)} }} }}\n'+needle)
    return replace_once(s,old,new)


def iterate(s,key):
    gate,nxt,idx,end,selector,valid,step,site=MASK_ITER[key]
    # This bit belongs to one meshlet (8-bit section index in its header).
    # A false bit cannot reject all later meshlets owned by the same lane.
    # Preserve the all-disabled sentinel, final iteration and bounds handling.
    needle=f'if (_{gate})\n                    {{\n                        if ((ulong)simd_active_threads_mask()) break;   // KK_WORKAROUND_9\n                    }}'
    require(s.count(needle)==1 and f'int _{step} = _{idx} + 32;' in s
            and f'uint(_{step}) >= _{end};' in s and f'_{nxt} = _{step};' in s
            and f'int _{idx} = _{nxt};' in s and f'dm_lg_go(dm_lg, dm_loop, {site}u)' in s,key+' stride')
    mask=re.search(r'float _\d+ = select\(0\.0, \(\*spvDescriptorSet0.cp_c6\).*?, _'+str(valid)+r'\);',s)[0]
    begin=f'int _{idx} = _{nxt};'
    s=replace_once(s,begin,begin+' bool prag_mask_valid = false;')
    declare=f'int _{nxt} = '+('_4293;' if key==FIRST else '_7447;')
    s=replace_once(s,declare,declare+' bool prag_past_mask = false;')
    s=replace_once(s,mask,mask+f' prag_mask_valid = _{valid};\n                            if (prag_hz[0] && !_{valid}) {{ {count(21)} }}')
    return replace_once(s,needle,f'''if (_{gate})
                    {{
                        if (prag_hz[0]) {{ {count(18)} }}
                        if (prag_mask_valid && as_type<uint>(_{selector}) != 0xa11c0de0u &&
                            uint(_{idx}) < _{end} && _{end} - uint(_{idx}) > 32u) {{
                            if (prag_hz[0]) {{ {count(19)} }}
                            prag_past_mask = true;
                            _{nxt} = _{idx} + 32;
                            _{gate} = false;
                            continue; // goes through dm_lg_go, just like the normal backedge
                        }}
                        if ((ulong)simd_active_threads_mask()) break;   // KK_WORKAROUND_9
                    }}''')


def transform(key,s):
    original=s
    require('[[buffer(12)]]' not in s and 'prag_hz' not in s,key+' probe')
    s=replace_once(s,'kernel void main0(','kernel void main0('+PROBE+', ')
    s=iterate(s,key)
    emitted='if (!_6573)' if key==FIRST else 'if (!_9243)'
    s=replace_once(s,emitted+'\n                        {' if key==FIRST else emitted+'\n                    {',
                   emitted+' {\n                        if (prag_hz[0] && prag_past_mask) { '+count(22)+' }')
    for site in SITES[key]:
        s=allocate(s,site)
    for gate in STORES[key]:
        a=f'if (_{gate})'
        s=replace_once(s,a,'if (prag_hz[0] && !_'+str(gate)+') { '+count(20)+' }\n'+a)
    for t in ('dm_loop_site ', 'dm_lg_go(', 'dm_prag_queue_poll(', 'atomic_thread_fence(',
              'atomic_compare_exchange_weak_explicit(', 'cp_t_cb65538_3040405A.sample('):
        require(s.count(t)==original.count(t),key+' changed '+t)
    require(s.count(MASK)==original.count(MASK)-3*len(SITES[key]),key+' ballots')
    return s
