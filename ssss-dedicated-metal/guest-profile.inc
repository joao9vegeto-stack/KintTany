// Statistical profiler: where each guest thread really spends its time.
// Every 20 ms it briefly stops a thread, reads its PC and frame chain, and lets
// it go. No allocation, lock or log happens while a thread is stopped.
// Only on request (RECOMP_SSSS_PROFILE): stopping every thread 50 times a second and naming
// each address costs the phone real work, and a thread that ends takes its stack with it.
#if defined(__APPLE__)&&defined(__aarch64__)&&defined(SSSS_PORT_SCHED_POLL)
#include <dlfcn.h>
#include <mach/mach.h>
#include <pthread.h>
#include <algorithm>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <vector>
extern "C" size_t ssss_aot_functions(const void***fn,const uint32_t**guest);
extern "C" void dispatch(void*,uint32_t);
namespace ssss_prof {
struct Thread{mach_port_t port;uintptr_t lo,hi;unsigned tid;};
static std::mutex mu;
static std::vector<Thread>& threads(){static auto*v=new std::vector<Thread>();return *v;}
static constexpr uintptr_t MASK=0x0000007fffffffffull;
struct Sample{uintptr_t pc,ra[24];int n;};
static bool grab(const Thread&t,Sample&s){
    if(thread_suspend(t.port)!=KERN_SUCCESS)return false;
    arm_thread_state64_t st;mach_msg_type_number_t n=ARM_THREAD_STATE64_COUNT;
    const bool ok=thread_get_state(t.port,ARM_THREAD_STATE64,(thread_state_t)&st,&n)==KERN_SUCCESS;
    s.n=0;
    if(ok){
        s.pc=uintptr_t(arm_thread_state64_get_pc(st))&MASK;
        s.ra[s.n++]=uintptr_t(arm_thread_state64_get_lr(st))&MASK;
        uintptr_t fp=uintptr_t(arm_thread_state64_get_fp(st))&MASK;
        while(s.n<24&&fp>=t.lo&&fp+16<=t.hi&&!(fp&15)){
            const uintptr_t*f=reinterpret_cast<const uintptr_t*>(fp);
            s.ra[s.n++]=f[1]&MASK;
            const uintptr_t next=f[0]&MASK;
            if(next<=fp)break;
            fp=next;
        }
    }
    thread_resume(t.port);
    return ok;
}
struct Map{std::vector<std::pair<uintptr_t,uint32_t>> v;};
static uint32_t guest_of(const Map&m,uintptr_t pc){
    auto i=std::upper_bound(m.v.begin(),m.v.end(),std::make_pair(pc,UINT32_MAX));
    if(i==m.v.begin())return 0;
    --i;
    return pc-i->first<0x40000?i->second:0;
}
static void run(){
    pthread_setname_np("ssss-profiler");
    Map m;const void**fn;const uint32_t*ga;const size_t count=ssss_aot_functions(&fn,&ga);
    m.v.reserve(count);
    for(size_t i=0;i<count;++i)m.v.emplace_back(uintptr_t(fn[i])&MASK,ga[i]);
    std::sort(m.v.begin(),m.v.end());
    // Everything in the AOT span is game code; the host links after or before it.
    const uintptr_t lo=m.v.empty()?0:m.v.front().first,hi=m.v.empty()?0:m.v.back().first+0x4000;
    struct Stat{unsigned n=0,wait=0,self=0,mem=0,disp=0,host=0;std::map<uint32_t,unsigned> guest;std::map<std::string,unsigned> sym,via;};
    std::map<unsigned,Stat> stats;std::map<uint32_t,unsigned> total;unsigned rounds=0;
    // A long wait of the main thread: what every other thread ran meanwhile.
    unsigned stalled=0;std::map<std::pair<unsigned,uint32_t>,unsigned> during;
    const auto stall_end=[&]{
        if(stalled>=5){
            std::vector<std::pair<unsigned,std::pair<unsigned,uint32_t>>> f;
            for(auto&x:during)f.emplace_back(x.second,x.first);
            std::sort(f.rbegin(),f.rend());
            char line[600];int at=snprintf(line,sizeof line,"SSSS_STALL samples=%u |",stalled);
            for(size_t i=0;i<f.size()&&i<20&&at<540;++i)at+=snprintf(line+at,sizeof line-size_t(at)," %u/%08x:%u",f[i].second.first,f[i].second.second,f[i].first);
            fprintf(stderr,"%s\n",line);
        }
        stalled=0;during.clear();
    };
    Dl_info own{};dladdr(reinterpret_cast<void*>(&run),&own);
    auto last=std::chrono::steady_clock::now();
    for(;;){
        std::this_thread::sleep_for(std::chrono::milliseconds(20));
        std::vector<Thread> now;{std::lock_guard<std::mutex> l(mu);now=threads();}
        for(const auto&t:now){
            Sample s;if(!grab(t,s))continue;
            Stat&q=stats[t.tid];++q.n;
            Dl_info d{};const bool named=dladdr(reinterpret_cast<void*>(s.pc),&d)&&d.dli_sname;
            if(named&&(strstr(d.dli_sname,"psynch")||strstr(d.dli_sname,"semwait")||strstr(d.dli_sname,"ulock_wait")||strstr(d.dli_sname,"mach_msg"))){++q.wait;if(t.tid==1)++stalled;continue;}
            if(t.tid==1)stall_end();
            uint32_t g=0;
            const bool self=s.pc>=lo&&s.pc<hi&&(g=guest_of(m,s.pc))!=0;
            for(int i=0;!g&&i<s.n;++i)if(s.ra[i]>=lo&&s.ra[i]<hi)g=guest_of(m,s.ra[i]);
            const uintptr_t mem=uintptr_t(&ssss_guest_ptr)&MASK,dis=uintptr_t(&dispatch)&MASK;
            if(s.pc>=mem&&s.pc<mem+96)++q.mem;
            else if(s.pc>=dis&&s.pc<dis+256)++q.disp;
            else if(self)++q.self;
            else{++q.host;
                char name[96];
                if(named)snprintf(name,sizeof name,"%.70s",d.dli_sname);
                else snprintf(name,sizeof name,"app+%lx",(unsigned long)(d.dli_fbase?(s.pc-uintptr_t(d.dli_fbase))&~0xffull:0));
                ++q.sym[name];}
            // Who asked for a copy or another system routine.
            if(!self&&d.dli_fbase&&d.dli_fbase!=own.dli_fbase){
                char via[200]="?";
                for(int i=0;i<s.n;++i){
                    Dl_info r{};
                    if(!dladdr(reinterpret_cast<void*>(s.ra[i]),&r)||r.dli_fbase!=own.dli_fbase)continue;
                    if(r.dli_sname)snprintf(via,sizeof via,"%.28s<%.60s/%08x",named?d.dli_sname:"?",r.dli_sname,g);
                    else snprintf(via,sizeof via,"%.28s<app+%lx/%08x",named?d.dli_sname:"?",(unsigned long)((s.ra[i]-uintptr_t(r.dli_fbase))&~0xffull),g);
                    break;
                }
                ++q.via[via];
            }
            if(g){++q.guest[g];++total[g];if(stalled&&t.tid!=1)++during[{t.tid,g}];}
        }
        const auto t=std::chrono::steady_clock::now();
        if(t-last<std::chrono::seconds(10))continue;
        last=t;
        for(auto&kv:stats){
            Stat&q=kv.second;const unsigned busy=q.n-q.wait;
            if(busy*50<q.n)continue;
            char line[1400];
            int at=snprintf(line,sizeof line,"SSSS_PROFILE tid=%u samples=%u busy=%.1f%% | game=%.1f%% memcheck=%.1f%% dispatch=%.1f%% host=%.1f%% | fn",
                kv.first,q.n,100.*busy/q.n,100.*q.self/busy,100.*q.mem/busy,100.*q.disp/busy,100.*q.host/busy);
            std::vector<std::pair<unsigned,uint32_t>> f;for(auto&x:q.guest)f.emplace_back(x.second,x.first);
            std::sort(f.rbegin(),f.rend());
            for(size_t i=0;i<f.size()&&i<16&&at<1000;++i)at+=snprintf(line+at,sizeof line-size_t(at)," %08x:%.1f",f[i].second,100.*f[i].first/busy);
            at+=snprintf(line+at,sizeof line-size_t(at)," | host");
            std::vector<std::pair<unsigned,std::string>> h;for(auto&x:q.sym)h.emplace_back(x.second,x.first);
            std::sort(h.rbegin(),h.rend());
            for(size_t i=0;i<h.size()&&i<6&&at<1290;++i)at+=snprintf(line+at,sizeof line-size_t(at)," %s:%.1f",h[i].second.c_str(),100.*h[i].first/busy);
            fprintf(stderr,"%s\n",line);
            if(kv.first!=1&&busy*5<q.n)continue;
            at=snprintf(line,sizeof line,"SSSS_PROFILE_VIA tid=%u |",kv.first);
            h.clear();for(auto&x:q.via)h.emplace_back(x.second,x.first);
            std::sort(h.rbegin(),h.rend());
            for(size_t i=0;i<h.size()&&i<12&&at<1250;++i)at+=snprintf(line+at,sizeof line-size_t(at)," %s:%.1f",h[i].second.c_str(),100.*h[i].first/busy);
            fprintf(stderr,"%s\n",line);
        }
        stats.clear();
        // The running list feeds hot-functions.txt; every 30 s is enough.
        if(++rounds%3)continue;
        std::vector<std::pair<unsigned,uint32_t>> f;unsigned sum=0;
        for(auto&x:total){f.emplace_back(x.second,x.first);sum+=x.second;}
        std::sort(f.rbegin(),f.rend());
        std::string row="SSSS_HOTLIST samples="+std::to_string(sum)+" functions="+std::to_string(f.size());
        for(size_t i=0;i<f.size()&&i<800;++i){char b[16];snprintf(b,sizeof b," %x",f[i].second);row+=b;}
        fprintf(stderr,"%s\n",row.c_str());
    }
}
struct Member{
    mach_port_t port=MACH_PORT_NULL;
    void join(){
        if(port!=MACH_PORT_NULL||!recomp_env("SSSS_PROFILE")||!sched_is_guest_thread())return;
        port=pthread_mach_thread_np(pthread_self());
        const uintptr_t top=uintptr_t(pthread_get_stackaddr_np(pthread_self()));
        std::lock_guard<std::mutex> l(mu);
        threads().push_back({port,top-pthread_get_stacksize_np(pthread_self()),top,guest_current_thread_id()});
        static bool started=false;
        if(!started){started=true;std::thread(run).detach();}
    }
    ~Member(){
        if(port==MACH_PORT_NULL)return;
        std::lock_guard<std::mutex> l(mu);
        auto&v=threads();v.erase(std::remove_if(v.begin(),v.end(),[&](const Thread&t){return t.port==port;}),v.end());
    }
};
static thread_local Member member;
}
#define SSSS_PROFILE_JOIN() ssss_prof::member.join()
#else
#define SSSS_PROFILE_JOIN() ((void)0)
#endif
