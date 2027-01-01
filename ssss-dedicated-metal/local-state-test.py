"""The local-state form of a lifted body must leave the same machine state.

Synthetic bodies in the lifter's own output format; no game code."""
import pathlib,subprocess,sys,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import local_state as S
STATE="""typedef struct {
    uint32_t eax, ecx, edx, ebx, esp, ebp, esi, edi;
    uint32_t eip;
    uint32_t cf, zf, sf, of, pf, af;
    double   st[8];
    int      fpu_top;
    XMM      xmm[8];
    uint32_t fpu_sw;
    uint16_t cs, ds, es, fs, gs, ss;
    uint32_t fs_base;
} CPU;
"""
H="""#pragma once
#include <stdint.h>
#include <string.h>
typedef union {
    float    f32[4];
    uint32_t u32[4];
    double   f64[2];
} XMM;

"""+STATE+"""
extern uint8_t g_mem[4096];
static inline XMM rdxm(uint32_t a){XMM x;memcpy(&x,g_mem+a,16);return x;}
static inline void wrxm(uint32_t a,XMM x){memcpy(g_mem+a,&x,16);}
static inline void fpush(CPU*c,double v){c->fpu_top=(c->fpu_top-1)&7;c->st[c->fpu_top]=v;}
static inline double fpop(CPU*c){double v=c->st[c->fpu_top];c->fpu_top=(c->fpu_top+1)&7;return v;}
static inline double*fst(CPU*c,int i){return &c->st[(c->fpu_top+i)&7];}
"""
def packed(d,s,op):return f"{{ XMM _s = {s}; XMM _d = c->xmm[{d}]; "+" ".join(f"c->xmm[{d}].f32[{i}] = _d.f32[{i}] {op} _s.f32[{i}];" for i in range(4))+" }"
def shuffle(d,s,p):return f"{{ XMM _s = {s}; XMM _d = c->xmm[{d}]; "+" ".join(f"c->xmm[{d}].u32[{i}] = _{'d' if i<2 else 's'}.u32[{k}];" for i,k in enumerate(p))+" }"
BODY="\n".join(["void L_00001000(CPU*c){","goto L_00001000;","L_00001000: ;",
 "fpush(c, 1.5);","c->xmm[1] = c->xmm[0];",packed(1,"rdxm((c->esi + 0x00000010u))","+"),
 packed(2,"c->xmm[1]","*"),packed(3,"c->xmm[3]","-"),packed(4,"c->xmm[2]","/"),
 shuffle(2,"c->xmm[2]",(3,1,0,2)),shuffle(5,"c->xmm[1]",(2,0,3,1)),"wrxm((c->esi + 0x00000020u), c->xmm[2]);",
 "*fst(c, 1) = (*fst(c, 1)) + (*fst(c, 0));","dispatch(c, 0x00002000u);",
 "*fst(c, 0) = (*fst(c, 0)) * (*fst(c, 2));","c->ecx = (uint32_t)(c->ecx - 1u);",
 "if(c->ecx & 1u)return;","c->edi = c->ecx ^ c->edi; (void)fpop(c);",
 "if(c->ecx & 6u)goto L_00001000;","return;","}"])
MAIN="""
#include <stdio.h>
#include <stdlib.h>
uint8_t g_mem[4096];
/* A callee that changes registers, memory and the depth of the x87 stack. */
#define CALLEE(c) c->eax+=c->ecx*7u;c->zf^=1;c->xmm[6].f32[1]+=c->xmm[1].f32[2];g_mem[40]^=(uint8_t)c->eax;c->fpu_top=(c->fpu_top+((c->eax&2u)?1:7))&7;c->st[c->fpu_top]+=0.25;
void base_call(CPU*c,uint32_t a){if(a!=0x2000u)abort();CALLEE(c)}
void dispatch(CPU*c,uint32_t a){base_call(c,a);}
void base_00001000(CPU*);void SSSS_HOT_00001000(CPU*);
int main(void){unsigned s=1,bad=0;
    for(int n=0;n<200000;n++){CPU a,b;uint8_t m[4096],r[4096];memset(&a,0,sizeof a);
#define R (s=s*1664525u+1013904223u,s>>8)
        uint32_t*w=&a.eax;for(int i=0;i<15;i++)w[i]=R;
        a.esi=64;for(int i=0;i<8;i++){a.st[i]=(int)(R%4001)-2000;for(int j=0;j<4;j++)a.xmm[i].f32[j]=((int)(R%4001)-2000)/8.0f+0.0625f;}
        a.fpu_top=R&7;a.fpu_sw=R;a.cs=(uint16_t)R;a.ss=(uint16_t)R;a.fs_base=R;
        for(int i=0;i<64;i++){float f=((int)(R%401)-200)/4.0f;memcpy(m+i*4,&f,4);}memset(m+256,0,sizeof m-256);
        b=a;memcpy(g_mem,m,4096);base_00001000(&a);memcpy(r,g_mem,4096);
        memcpy(g_mem,m,4096);SSSS_HOT_00001000(&b);
        bad+=memcmp(&a,&b,sizeof a)||memcmp(r,g_mem,4096);}
    if(bad){printf("SSSS_LOCAL_STATE_TEST_FAILED %u\\n",bad);return 1;}
    puts("SSSS_LOCAL_STATE_TEST_OK cases=200000");return 0;}
"""
def main():
    cc=sys.argv[1] if len(sys.argv)>1 else "clang"
    local=S.body(BODY,0x1000)
    if local.count(".v = c->xmm")!=4 or local.count("__builtin_shufflevector(c->")!=2 or local.count("ssss_local_store(")!=2:
        raise SystemExit("Local body lost a rewrite")
    for bad in (STATE.replace("fs_base","tls_base"),STATE.replace("    int      fpu_top;","    int      fpu_top;\n    uint32_t extra;")):
        try:S.header(H.replace(STATE,bad))
        except RuntimeError:pass
        else:raise SystemExit("Changed CPU layout accepted")
    with tempfile.TemporaryDirectory() as t:
        d=pathlib.Path(t);(d/"local").mkdir();(d/"cpu.h").write_text(H);(d/"local/cpu.h").write_text(S.header(H))
        (d/"base.c").write_text('#include "cpu.h"\nvoid base_call(CPU*,uint32_t);\n'+BODY.replace("L_00001000(CPU*c)","base_00001000(CPU*c)").replace("dispatch(","base_call("))
        # The two game-specific helper headers are not part of this test.
        (d/"local/local.c").write_text(S.PREFIX.replace('#include "ssss_cpu_query.h"\n#include "ssss_x87_control.h"\n',"")+S.copies()+local)
        (d/"main.c").write_text('#include "cpu.h"\n'+MAIN)
        flags=[cc,"-std=gnu11","-O3","-ffp-contract=off","-Wno-psabi"]
        jobs=[subprocess.Popen(flags+["-I",str(d),"-c",str(d/("local/local.c" if n=="local" else f"{n}.c")),"-o",str(d/f"{n}.o")]) for n in ("base","local","main")]
        if any([j.wait() for j in jobs]):raise SystemExit("Compile failed")
        subprocess.run([cc,*(str(d/f"{n}.o") for n in ("base","local","main")),"-o",str(d/"t")],check=True)
        subprocess.run([str(d/"t")],check=True)
main()
