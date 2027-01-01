// Workers created by _beginthreadex must really run beside the baton holder,
// and every shim they reach must stay correct. Guest code is stood in for by a
// registered module, so this needs no original image.
#include "../imports.h"
#include "../loader.h"
#include "../memory.h"
#include "../win32.h"
#include "../../platform/os.h"
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>
extern "C" int ssss_import_plain(X86*,uint32_t);
extern "C" int ssss_import_free(X86*,uint32_t);
static int checks;
static std::atomic<int> failures{0};
#define CHECK(x) do{++checks;if(!(x)){++failures;std::fprintf(stderr,"%d: %s\n",__LINE__,#x);}}while(0)
#define WORKER(x) do{if(!(x)){++failures;std::fprintf(stderr,"worker %d: %s\n",__LINE__,#x);}}while(0)
static constexpr uint32_t BASE=0x02000000u;
static constexpr int THREADS=6,ROUNDS=4000;
static std::atomic<int> alone{0},inside{0},peak{0};
static std::atomic<bool> release{false};
static uint32_t section,counter,event;
static uint32_t enter,leave,set,copy,rnd,seed,root,lg,err; // the loader binds these before any worker
static uint32_t shim(const char*dll,const char*name){return imports_resolve(dll,name);}
// The same order as the native bridge: plain, then baton-free, then ordinary.
static uint32_t call(X86*c,uint32_t target,std::initializer_list<uint32_t> args,bool cdecl=false){
    const uint32_t esp=c->r[R_ESP];
    uint32_t sp=esp-4u*uint32_t(args.size());
    uint32_t at=sp;for(uint32_t a:args){wr32(at,a);at+=4;}
    sp-=4;wr32(sp,0x1234);c->r[R_ESP]=sp;
    const bool free=sched_free_running();
    if(!(ssss_import_plain(c,target)||(free&&ssss_import_free(c,target))))
        WORKER(imports_dispatch(c,target));
    WORKER(c->eip==0x1234&&c->r[R_ESP]==(cdecl?sp+4:esp));
    c->r[R_ESP]=esp;
    return c->r[R_EAX];
}
static void finish(X86*c,uint32_t value){c->r[R_EAX]=value;c->eip=rd32(c->r[R_ESP]);c->r[R_ESP]+=4;}
// Progresses only if it runs while the main thread keeps the baton.
static void beside(X86*c){
    WORKER(sched_free_running()&&!sched_holds_baton());
    alone.store(1);
    while(!release.load())os_sleep_us(50);
    finish(c,7);
}
// The iOS event loop: it sleeps for the slice it is given and cannot hear the scheduler.
static std::atomic<double> deaf_sleep{0};
static int deaf_waiter(double seconds){
    deaf_sleep.store(deaf_sleep.load()+seconds);
    if(seconds>0)os_sleep_us(unsigned(seconds*1e6));
    return 0;
}
static uint32_t ask,answer,wait_one;
static constexpr int ANSWERS=40;
// A job worker: computes free for a moment, then reports through an event.
static void answering(X86*c){
    for(int i=0;i<ANSWERS;++i){
        call(c,wait_one,{ask,4000});
        os_sleep_us(1000);
        call(c,set,{answer});
    }
    finish(c,9);
}
// The game's crew: all start together, share one queue, and the main thread
// sleeps until every one has reported.
static constexpr int CREW=3,ROUNDS_OF_WORK=200,PIECES=24;
static uint32_t go,done,give,tries,left,taken;
static std::atomic<int> owners{0},crew_now{0},crew_peak{0};
static void crew(X86*c){
    for(int r=0;r<ROUNDS_OF_WORK;++r){
        call(c,wait_one,{go,4000});
        const int now=crew_now.fetch_add(1)+1;
        int old=crew_peak.load();while(now>old&&!crew_peak.compare_exchange_weak(old,now));
        for(;;){
            if(!call(c,tries,{section}))continue;  // another one owns the queue
            WORKER(owners.fetch_add(1)==0);
            const uint32_t n=rd32(left);
            if(n){wr32(left,n-1);wr32(taken,rd32(taken)+1);}
            owners.fetch_sub(1);
            call(c,leave,{section});
            if(!n)break;
            os_sleep_us(30);
        }
        crew_now.fetch_sub(1);
        call(c,give,{done,1,0});
    }
    finish(c,11);
}
static void busy(X86*c){
    const uint32_t id=rd32(c->r[R_ESP]+4),buf=c->r[R_ESP]-4096;
    c->r[R_ESP]-=8192;
    call(c,seed,{id},true);
    uint32_t state=id;
    for(int i=0;i<ROUNDS;++i){
        const int now=inside.fetch_add(1)+1;
        int old=peak.load();while(now>old&&!peak.compare_exchange_weak(old,now));
        for(int j=0;j<64;++j)wr8(buf+j,uint8_t(id+i+j));
        call(c,copy,{buf+128,buf,64},true);
        WORKER(!std::memcmp(gm_ptr(buf),gm_ptr(buf+128),64));
        state=state*214013u+2531011u;
        WORKER(call(c,rnd,{},true)==((state>>16)&32767));
        double x=double(i);uint64_t bits;std::memcpy(&bits,&x,8);
        call(c,root,{uint32_t(bits),uint32_t(bits>>32)},true);
        WORKER(std::fabs(fpop(c)-std::sqrt(x))<1e-12);
        inside.fetch_sub(1);
        call(c,enter,{section});
        wr32(counter,rd32(counter)+1);
        call(c,leave,{section});
        if(i%256==0){
            call(c,lg,{0,0},true);                 // a pole: takes the baton for errno
            fpop(c);
            WORKER(rd32(call(c,err,{},true))==34);
            call(c,set,{event});
            WORKER(sched_free_running());          // and runs free again
        }
    }
    c->r[R_ESP]+=8192;
    finish(c,id);
}
int main(){
    setenv("RECOMP_SCHED","parallel",1);setenv("RECOMP_GUEST_CPUS","3",1);
    mem_init();imports_init();win32_init(".");
    X86*c=loader_context();loader_init_context(c);sched_set_guest_thread(true);
    enter=shim("kernel32.dll","EnterCriticalSection");leave=shim("kernel32.dll","LeaveCriticalSection");
    set=shim("kernel32.dll","SetEvent");copy=shim("msvcr100.dll","memcpy");rnd=shim("msvcr100.dll","rand");
    seed=shim("msvcr100.dll","srand");root=shim("msvcr100.dll","sqrt");lg=shim("msvcr100.dll","log10");
    err=shim("msvcr100.dll","_errno");
    static const uint32_t entries[]={BASE+0x1000,BASE+0x2000,BASE+0x3000,BASE+0x4000};
    static void(*const fns[])(X86*)={beside,busy,answering,crew};
    static RecompHookFn hooks[4]{};static uint8_t hooked[4]{};
    static RecompModule module{};
    module.name="test.dll";module.base=BASE;module.end=BASE+0x10000;
    module.func_addrs=entries;module.func_count=4;module.base_ptrs=fns;
    module.hook_ptrs=hooks;module.hooked=hooked;
    recomp_module_register(&module);
    auto begin=[&](uint32_t rva,uint32_t arg){
        const uint32_t args[]={0,0,BASE+rva,arg,0,0};
        return guest_call(c,shim("msvcr100.dll","_beginthreadex"),args,6);
    };
    auto kernel=[&](const char*n,std::initializer_list<uint32_t> a){
        return guest_call(c,shim("kernel32.dll",n),a.begin(),int(a.size()));
    };
    const uint32_t cell=heap_alloc(256,true);section=cell;counter=cell+64;
    kernel("InitializeCriticalSection",{section});
    event=kernel("CreateEventA",{0,1,0,0});

    uint32_t h=begin(0x1000,0);CHECK(h);
    for(int i=0;i<2000&&!alone.load();++i)recomp_backedge_poll(),os_sleep_us(100);
    CHECK(alone.load()==1);
    CHECK(sched_holds_baton());
    release.store(true);
    CHECK(kernel("WaitForSingleObject",{h,4000})==0);
    CHECK(kernel("GetExitCodeThread",{h,cell+128})&&rd32(cell+128)==7);

    const uint32_t many=cell+160;
    for(uint32_t i=0;i<THREADS;++i){const uint32_t t=begin(0x2000,100+i);CHECK(t);wr32(many+4*i,t);}
    for(int i=0;i<200;++i){ // the main thread keeps calling shims beside them
        kernel("GetTickCount",{});
        kernel("EnterCriticalSection",{section});
        kernel("LeaveCriticalSection",{section});
    }
    CHECK(kernel("WaitForMultipleObjects",{THREADS,many,1,20000})==0);
    CHECK(rd32(counter)==uint32_t(THREADS*ROUNDS));
    CHECK(kernel("WaitForSingleObject",{event,0})==0);
    for(uint32_t i=0;i<THREADS;++i)
        CHECK(kernel("GetExitCodeThread",{rd32(many+4*i),cell+128})&&rd32(cell+128)==100+i);
    CHECK(inside.load()==0&&peak.load()>=2);
    // The answer must wake the main thread when it comes, not when the slice ends.
    wait_one=shim("kernel32.dll","WaitForSingleObject");
    ask=kernel("CreateEventA",{0,0,0,0});answer=kernel("CreateEventA",{0,0,0,0});
    const uint32_t job=begin(0x3000,0);CHECK(job);
    host_set_idle_waiter(deaf_waiter);
    const uint64_t from=os_monotonic_ns();
    for(int i=0;i<ANSWERS;++i){kernel("SetEvent",{ask});CHECK(kernel("WaitForSingleObject",{answer,4000})==0);}
    const double each=double(os_monotonic_ns()-from)*1e-6/ANSWERS;
    std::printf("SSSS_WORKER_ANSWER_MS %.2f deaf_ms=%.1f\n",each,deaf_sleep.load()*1e3);
    CHECK(each<10.0);
    CHECK(kernel("WaitForSingleObject",{job,4000})==0);
    CHECK(kernel("GetProcessAffinityMask",{0xffffffffu,cell+128,cell+132})&&rd32(cell+128)==7&&rd32(cell+132)==7);
    give=shim("kernel32.dll","ReleaseSemaphore");tries=shim("kernel32.dll","TryEnterCriticalSection");
    go=kernel("CreateSemaphoreA",{0,0,CREW,0});done=kernel("CreateSemaphoreA",{0,0,CREW,0});
    left=cell+192;taken=cell+196;wr32(taken,0);
    uint32_t members[CREW];for(auto&m:members){m=begin(0x4000,0);CHECK(m);}
    const uint64_t start=os_monotonic_ns();
    for(int r=0;r<ROUNDS_OF_WORK;++r){
        wr32(left,PIECES);
        kernel("ReleaseSemaphore",{go,CREW,0});
        for(int i=0;i<CREW;++i)if(kernel("WaitForSingleObject",{done,4000})!=0)++failures;
        if(rd32(left)!=0||rd32(taken)!=uint32_t((r+1)*PIECES))++failures;
    }
    const double round=double(os_monotonic_ns()-start)*1e-6/ROUNDS_OF_WORK;
    for(uint32_t m:members)CHECK(kernel("WaitForSingleObject",{m,4000})==0);
    host_set_idle_waiter(nullptr);
    std::printf("SSSS_WORKER_CREW round_ms=%.3f peak=%d\n",round,crew_peak.load());
    CHECK(crew_peak.load()>=2);CHECK(round<10.0);
    // Comparing names, as the game's animation loader does, needs no baton.
    {
        const uint32_t cmp=shim("msvcr100.dll","_stricmp"),a=cell+200,b=cell+216;
        std::strcpy((char*)gm_ptr(a),"Bip01 L Hand");std::strcpy((char*)gm_ptr(b),"BIP01 l hANd");
        auto ask_plain=[&](uint32_t f,uint32_t x,uint32_t y){
            const uint32_t esp=c->r[R_ESP];wr32(esp-4,y);wr32(esp-8,x);wr32(esp-12,0x1234);c->r[R_ESP]=esp-12;
            CHECK(ssss_import_plain(c,f)==1);c->r[R_ESP]=esp;return c->r[R_EAX];
        };
        CHECK(ask_plain(cmp,a,b)==0);wr8(b+11,'x');CHECK(ask_plain(cmp,a,b)!=0);
        CHECK(ask_plain(shim("msvcr100.dll","strrchr"),a,' ')==a+7);
    }
    // The game's frame limiter: long sleeps instead of a spin, and never past the frame.
    {
        const uint32_t sleep=shim("kernel32.dll","Sleep"),qpc=shim("kernel32.dll","QueryPerformanceCounter");
        const uint32_t limiter=cell+224-0x280;const float period=1.f/60;std::memcpy(gm_ptr(cell+224),&period,4);
        unsigned turns=0;double worst=0,sum=0;int over=0;
        for(int f=0;f<60;++f){
            guest_call(c,qpc,(const uint32_t[]){cell+232},1);
            const uint64_t from=uint64_t(rd32(cell+236))<<32|rd32(cell+232);
            uint64_t now=from;
            while(double(now-from)*1e-7<period){
                ++turns;
                const uint32_t esp=c->r[R_ESP],esi=c->r[R_ESI],edi=c->r[R_EDI],ebx=c->r[R_EBX];
                c->r[R_ESI]=limiter;c->r[R_EDI]=uint32_t(from);c->r[R_EBX]=uint32_t(from>>32);
                wr32(esp-4,0);wr32(esp-8,0x44494c);c->r[R_ESP]=esp-8;
                CHECK(imports_dispatch(c,sleep)&&c->eip==0x44494c&&c->r[R_ESP]==esp);
                c->r[R_ESI]=esi;c->r[R_EDI]=edi;c->r[R_EBX]=ebx;c->r[R_ESP]=esp;
                guest_call(c,qpc,(const uint32_t[]){cell+232},1);
                now=uint64_t(rd32(cell+236))<<32|rd32(cell+232);
            }
            const double late=double(now-from)*1e-7-period;
            sum+=late;worst=std::max(worst,late);over+=late>0.001;
        }
        std::printf("SSSS_FRAME_WAIT turns_per_frame=%.1f late_ms=%.3f worst_ms=%.2f over=%d\n",turns/60.,sum/60*1e3,worst*1e3,over);
        CHECK(turns>60);CHECK(over <= 25);
    }
    // With the baton too, a section owned elsewhere is refused.
    wr32(section+12,0x7777);
    CHECK(kernel("TryEnterCriticalSection",{section})==0);
    wr32(section+12,0);
    CHECK(kernel("TryEnterCriticalSection",{section})==1);
    kernel("LeaveCriticalSection",{section});
    sched_set_guest_thread(false);
    std::printf("SSSS_PARALLEL_RUNTIME %d %d peak=%d\n",checks,failures.load(),peak.load());
    return failures?1:0;
}
