"""Keep one guest function's registers in a local copy.

The lifter addresses every register through the shared CPU structure, so the
compiler has to spill and reload all of them around each guest store. For a
long function without many calls it is enough to work on a local copy and
publish it around every call and at return. Lane-by-lane bodies become one
vector operation. Instructions, rounding, physical x87 slots and the visible
state at each boundary stay the same.

The x87 stack is indexed by a variable: inside one object it would keep the
whole copy in memory, so the local view holds it apart.
"""
import re
# Long vector functions of the particle worker, which the frame waits for.
ENTRIES={0x00e6aa40,0x00e69f90,0x00e6a3c0}
LANES=re.compile(r"\{ XMM _s = (?P<s>[^;]+); XMM _d = c->xmm\[(?P<d>\d)\]; (?P<b>[^{}]*) \}")
def vector(m):
    st=[x.strip() for x in m["b"].split(";") if x.strip()]
    if len(st)!=4:return m[0]
    D=f"c->xmm[{m['d']}]"
    for op in "+-*/":
        if st==[f"{D}.f32[{i}] = _d.f32[{i}] {op} _s.f32[{i}]" for i in range(4)]:
            return f"{{ XMM _s = {m['s']}; {D}.v = {D}.v {op} _s.v; }}"
    pick=[]
    for i,x in enumerate(st):
        q=re.fullmatch(re.escape(D)+rf"\.u32\[{i}\] = (_d|_s)\.u32\[([0-3])\]",x)
        if not q:return m[0]
        pick.append(int(q[2])+(4 if q[1]=="_s" else 0))
    return f"{{ XMM _s = {m['s']}; {D}.v = __builtin_shufflevector({D}.v,_s.v,{','.join(map(str,pick))}); }}"
def header(text):
    """GCPU is the shared layout; CPU becomes the local view."""
    a="typedef union {\n    float    f32[4];"
    if text.count(a)!=1:raise RuntimeError("XMM layout changed")
    text=text.replace(a,"typedef float ssss_v4 __attribute__((vector_size(16),aligned(8)));\n"+a+"\n    ssss_v4  v;",1)
    i=text.find("typedef struct {\n    uint32_t eax");j=text.find("} CPU;",i)+6
    state=text[i:j]
    if i<0 or j<6 or state.count("double   st[8];")!=1:raise RuntimeError("CPU layout changed")
    fields=set(re.findall(r"\b([a-z_0-9]+)(?=[,;\[])",re.sub(r"/\*.*?\*/","",state,flags=re.S)))
    if fields!={*SCALARS,"st","xmm","fpu_top"}:raise RuntimeError("CPU fields changed")
    shared=state.replace("} CPU;","} GCPU;")
    return text[:i]+shared+"\n"+state.replace("double   st[8];","double  *st;")+text[j:]
def body(text,addr):
    old=f"void L_{addr:08X}(CPU*c){{"
    if text.count(old)!=1 or not text.startswith(old):raise ValueError("function signature mismatch")
    t=text[len(old):]
    if "dispatch_jmp(" in t or "&ssss_" in t:raise ValueError("unsupported exit")
    t=LANES.sub(vector,t)
    t=re.sub(r"\bdispatch\(c,","SSSS_LOCAL_CALL(",t)
    t=re.sub(r"\breturn;","{ssss_local_store(g,c,base);return;}",t)
    return f"void SSSS_HOT_{addr:08X}(GCPU*restrict g){{\nSSSS_LOCAL_STATE;\n{t}"
SCALARS="eax ecx edx ebx esp ebp esi edi eip cf zf sf of pf af fpu_sw cs ds es fs gs ss fs_base".split()
def copies():
    def copy(a,b):return "".join(f"{a}->{x}={b}->{x};" for x in SCALARS)+"".join(f"{a}->xmm[{i}]={b}->xmm[{i}];" for i in range(8))
    load="".join(f"l->st[{i}]=g->st[(base+{i})&7];" for i in range(8))
    store="".join(f"g->st[(base+{i})&7]=l->st[{i}];" for i in range(8))
    inline="static inline __attribute__((always_inline)) void "
    return f"""
{inline}ssss_local_load(const GCPU*restrict g,CPU*restrict l,int base){{{copy('l','g')}{load}}}
{inline}ssss_local_store(GCPU*restrict g,const CPU*restrict l,int base){{{copy('g','l')}{store}g->fpu_top=(l->fpu_top+base)&7;}}
#define SSSS_LOCAL_STATE double ssss_st[8];CPU ssss_l;ssss_l.st=ssss_st;CPU*const c=&ssss_l;int base=g->fpu_top;c->fpu_top=0;ssss_local_load(g,c,base)
#define SSSS_LOCAL_CALL(a) do{{ssss_local_store(g,c,base);dispatch(g,(a));base=g->fpu_top-c->fpu_top;ssss_local_load(g,c,base);}}while(0)
"""
PREFIX='#include "cpu.h"\n#include "ssss_cpu_query.h"\n#include "ssss_x87_control.h"\n#include <stdio.h>\n#include <stdlib.h>\nvoid dispatch(GCPU*,uint32_t);\n'
