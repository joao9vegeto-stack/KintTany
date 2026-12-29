#include "cpu.h"
#include "wire.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
uint32_t g_image_delta;
typedef struct{uint32_t a;void(*fn)(CPU*);} Entry;
#include "native_registry.inc"
#ifdef SSSS_VC10_SCOPED
#include "checkpoint.h"
extern void SSSS_candidate_0089AB90(CPU*);
extern void SSSS_candidate_0089FA20(CPU*);
extern int ssss_host_is_vc10_longjmp(uint32_t);
extern int ssss_guest_range_valid(uint32_t,size_t);
#endif
static void pack(Wire*w,CPU*c){
    w->r[0]=c->eax;w->r[1]=c->ecx;w->r[2]=c->edx;w->r[3]=c->ebx;
    w->r[4]=c->esp;w->r[5]=c->ebp;w->r[6]=c->esi;w->r[7]=c->edi;
    w->eip=c->eip;w->cf=c->cf;w->zf=c->zf;w->sf=c->sf;w->of=c->of;
    w->pf=c->pf;w->af=c->af;w->fs=c->fs_base;w->top=c->fpu_top;w->sw=c->fpu_sw;
    memcpy(w->st,c->st,sizeof w->st);memcpy(w->xmm,c->xmm,sizeof w->xmm);
}
static void unpack(CPU*c,Wire*w){
    c->eax=w->r[0];c->ecx=w->r[1];c->edx=w->r[2];c->ebx=w->r[3];
    c->esp=w->r[4];c->ebp=w->r[5];c->esi=w->r[6];c->edi=w->r[7];
    c->eip=w->eip;c->cf=w->cf;c->zf=w->zf;c->sf=w->sf;c->of=w->of;
    c->pf=w->pf;c->af=w->af;c->fs_base=w->fs;c->fpu_top=w->top&7;c->fpu_sw=w->sw;
    memcpy(c->st,w->st,sizeof c->st);memcpy(c->xmm,w->xmm,sizeof c->xmm);
}
static size_t lookup(uint32_t a){size_t l=0,h=sizeof registry/sizeof registry[0];while(l<h){size_t m=l+(h-l)/2;if(registry[m].a<a)l=m+1;else h=m;}return l;}
int ssss_aot_has(uint32_t a){size_t i=lookup(a);return i<sizeof registry/sizeof registry[0]&&registry[i].a==a;}
void dispatch(CPU*c,uint32_t a){
    if(g_image_delta){fprintf(stderr,"IMAGE_DELTA_UNSUPPORTED %08x\n",g_image_delta);fflush(stderr);abort();}
#ifdef SSSS_VC10_SCOPED
    /* Only the two verified caller entries are overridden. The original
     * archive remains intact; all other entries keep the baseline dispatch. */
    if(a==0x0089AB90u){SSSS_candidate_0089AB90(c);return;}
    if(a==0x0089FA20u){SSSS_candidate_0089FA20(c);return;}
    if(ssss_host_is_import(a)){
        if(ssss_host_is_vc10_longjmp(a)){
            if(ssss_guest_range_valid(c->esp,12)){
                uint32_t key=rd32(c->esp+4u);
                if(ssss_guest_range_valid(key,40) &&
                   ssss_guest_range_valid(c->fs_base,4)){
                    uint32_t registration=rd32(c->fs_base);
                    if(registration==UINT32_MAX ||
                       ssss_guest_range_valid(registration,16)){
                        ssss_checkpoint_try_longjmp(c,key,(int32_t)rd32(c->esp+8u),rd32);
                    }
                }
            }
            /* Never manufacture a return from a rejected nonlocal transfer. */
            fputs("SSSS_VC10_LONGJMP_UNSUPPORTED_CONTEXT\n",stderr);abort();
        }
        Wire w={0};pack(&w,c);
        ssss_checkpoint_barrier_enter();
        ssss_host_import(&w,a);
        ssss_checkpoint_barrier_leave();
        unpack(c,&w);return;
    }
#else
    if(ssss_host_is_import(a)){Wire w={0};pack(&w,c);ssss_host_import(&w,a);unpack(c,&w);return;}
#endif
    if(ssss_aot_has(a)){registry[lookup(a)].fn(c);return;}
    fprintf(stderr,"UNRESOLVED_NATIVE_TARGET %08x\n",a);abort();
}
void dispatch_jmp(CPU*c,uint32_t a){dispatch(c,a);}
void ssss_aot_enter(Wire*w,uint32_t a){CPU c={0};unpack(&c,w);dispatch(&c,a);pack(w,&c);}
