/* Native bootstrap and strict Win32 ABI dispatch. Game code is never invoked by tests. */
#include "cpu.h"
#include "boot.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <pthread.h>
#include <stdatomic.h>

int ssss_guest_init(size_t size);
void ssss_guest_destroy(void);
#define ARENA_SIZE 0x20000000u
#define STACK_TOP 0x1e000000u
#define TEB_BASE 0x1f000000u
#define TRAMP_BASE 0x1ff00000u
#define TICKS_PER_SECOND 1000000000ull
static _Thread_local uint32_t win_last_error;
static _Thread_local uint32_t guest_thread_id;
static atomic_uint next_thread_id=1;

static uint64_t ns_clock(clockid_t which) {
    struct timespec t;
    if(clock_gettime(which,&t)) abort();
    return (uint64_t)t.tv_sec*1000000000ull+(uint64_t)t.tv_nsec;
}
static int inside(uint64_t a,uint64_t n,uint64_t limit) {return a<=limit&&n<=limit-a;}
int ssss_map_image(const void *input,size_t length) {
    const unsigned char *file=input;
    const SsssImage *m=&ssss_image;
    if(!file||length<64||file[0]!='M'||file[1]!='Z'||
       !inside(m->image_base,m->image_size,STACK_TOP-0x800000u)||
       m->image_base<0x10000u||!inside(m->entry,1,(uint64_t)m->image_base+m->image_size)||
       m->entry<m->image_base||!inside(0,m->header_size,length)||m->header_size>m->image_size)
       return 0;
    uint32_t peoff;memcpy(&peoff,file+0x3c,4);
    if(!inside(peoff,24,length)||memcmp(file+peoff,"PE\0\0",4)) return 0;
    for(size_t i=0;i<m->nsections;i++){
        SsssSection s=m->sections[i];
        uint32_t size=s.raw_size>s.virtual_size?s.raw_size:s.virtual_size;
        if(!inside(s.raw,s.raw_size,length)||!inside(s.rva,size,m->image_size)) return 0;
    }
    for(size_t i=0;i<m->nimports;i++){
        SsssImport t=m->imports[i];
        if(t.iat<m->image_base||!inside(t.iat,4,(uint64_t)m->image_base+m->image_size)||
           t.trampoline!=TRAMP_BASE+16u*i||!inside(t.trampoline,16,ARENA_SIZE))return 0;
    }
    if(ssss_guest_init(ARENA_SIZE))return 0;
    memcpy(ssss_guest_ptr(m->image_base,m->header_size),file,m->header_size);
    for(size_t i=0;i<m->nsections;i++){
        SsssSection s=m->sections[i];
        if(s.raw_size) memcpy(ssss_guest_ptr(m->image_base+s.rva,s.raw_size),file+s.raw,s.raw_size);
    }
    for(size_t i=0;i<m->nimports;i++)wr32(m->imports[i].iat,m->imports[i].trampoline);
    return 1;
}
static uint32_t arg(CPU*c,unsigned i){return rd32(c->esp+4+4*i);}
static void ret(CPU*c,unsigned argc,uint32_t eax){
    c->eip=rd32(c->esp);c->esp+=4+4*argc;c->eax=eax;
}
typedef void(*Handler)(CPU*);
typedef struct{const char*dll,*name;Handler fn;} Shim;
static void get_error(CPU*c){ret(c,0,win_last_error);}
static void set_error(CPU*c){win_last_error=arg(c,0);ret(c,1,0);}
static void get_tick(CPU*c){ret(c,0,(uint32_t)(ns_clock(CLOCK_MONOTONIC)/1000000ull));}
static void qpc(CPU*c){wr64(arg(c,0),ns_clock(CLOCK_MONOTONIC));ret(c,1,1);}
static void qpf(CPU*c){wr64(arg(c,0),TICKS_PER_SECOND);ret(c,1,1);}
static void proc_id(CPU*c){ret(c,0,(uint32_t)getpid());}
static void thread_id(CPU*c){if(!guest_thread_id)guest_thread_id=atomic_fetch_add(&next_thread_id,1);ret(c,0,guest_thread_id);}
static void system_filetime(CPU*c){
    uint64_t ft=ns_clock(CLOCK_REALTIME)/100ull+116444736000000000ull;
    wr64(arg(c,0),ft);ret(c,1,0);
}
static const Shim shims[]={
    {"kernel32.dll","GetLastError",get_error},
    {"kernel32.dll","SetLastError",set_error},
    {"kernel32.dll","GetTickCount",get_tick},
    {"kernel32.dll","QueryPerformanceCounter",qpc},
    {"kernel32.dll","QueryPerformanceFrequency",qpf},
    {"kernel32.dll","GetCurrentProcessId",proc_id},
    {"kernel32.dll","GetCurrentThreadId",thread_id},
    {"kernel32.dll","GetSystemTimeAsFileTime",system_filetime},
    {"winmm.dll","timeGetTime",get_tick}
};
static Handler find(const char*dll,const char*name){
    for(size_t i=0;i<sizeof shims/sizeof shims[0];i++)
        if(!strcmp(dll,shims[i].dll)&&!strcmp(name,shims[i].name))return shims[i].fn;
    return NULL;
}
size_t ssss_supported_imports(void){
    size_t n=0;
    for(size_t i=0;i<ssss_image.nimports;i++)n+=find(ssss_image.imports[i].dll,ssss_image.imports[i].name)!=NULL;
    return n;
}
int ssss_import_dispatch(CPU*c,uint32_t target){
    if(target<TRAMP_BASE||(target-TRAMP_BASE)%16)return 0;
    size_t i=(target-TRAMP_BASE)/16;
    if(i>=ssss_image.nimports)return 0;
    const SsssImport*t=&ssss_image.imports[i];
    Handler fn=find(t->dll,t->name);
    if(!fn){fprintf(stderr,"UNIMPLEMENTED_IMPORT %s!%s\n",t->dll,t->name);abort();}
    fn(c);return 1;
}
static void prep(CPU*c,unsigned argc,uint32_t a){
    memset(c,0,sizeof *c);c->esp=STACK_TOP-32;c->fs_base=TEB_BASE;
    wr32(c->esp,0x12345678u);
    if(argc)wr32(c->esp+4,a);
}
int ssss_abi_selftest(void){
    CPU c;
    const uint32_t data=STACK_TOP-128;
    prep(&c,1,1234);set_error(&c);
    if(c.esp!=STACK_TOP-24||c.eip!=0x12345678u)return 0;
    prep(&c,0,0);get_error(&c);if(c.eax!=1234||c.esp!=STACK_TOP-28)return 0;
    prep(&c,1,data);qpf(&c);if(!c.eax||rd64(data)!=TICKS_PER_SECOND)return 0;
    prep(&c,1,data);qpc(&c);uint64_t t=rd64(data);
    prep(&c,1,data);qpc(&c);if(!t||rd64(data)<t)return 0;
    prep(&c,0,0);thread_id(&c);uint32_t tid=c.eax;
    prep(&c,0,0);thread_id(&c);if(!tid||tid!=c.eax)return 0;
    for(size_t i=0;i<ssss_image.nimports;i++){
        const SsssImport*t=&ssss_image.imports[i];
        if(rd32(t->iat)!=t->trampoline)return 0;
        if(!strcmp(t->dll,"kernel32.dll")&&!strcmp(t->name,"GetLastError")){
            prep(&c,0,0);if(!ssss_import_dispatch(&c,t->trampoline)||c.eax!=1234)return 0;
        }
    }
    return 1;
}
