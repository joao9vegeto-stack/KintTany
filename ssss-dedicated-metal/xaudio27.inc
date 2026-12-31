// Clean-room XAudio2 2.7 guest ABI, local PCM through the existing host mixer.
// No Windows DLL, no synthetic completion timer. Unsupported effects, submix
// graphs and compressed buffers return explicit failure. Guest callbacks are
// delivered by the guest frame pump, never called on the real-time audio thread.
#include "../platform/os.h"
#include <algorithm>
#include <atomic>
#include <array>
#include <cmath>
#include <cstring>
#include <deque>
#include <functional>
#include <map>
#include <mutex>
#include <vector>
namespace {
constexpr uint32_t XA_BAD=0x88960001u,XA_FAIL=0x80004005u,XA_NI=0x80004001u,XA_OOM=0x8007000eu;
struct XaBuffer {
    std::vector<float> pcm;
    uint32_t frames=0,begin=0,end=0,loop_start=0,loop_end=0,loops=0,ctx=0,flags=0;
    double pos=0;bool began=false;
};
struct XaVoice {
    uint32_t owner=0,channels=2,rate=48000,bits=16,tag=1,flags=0,callback=0;
    bool master=false,started=false,connected=true;
    float volume=1,ratio=1,maxratio=2;std::array<float,8> gains{1,1,1,1,1,1,1,1};
    std::array<float,64> matrix{};uint32_t matrix_out=0;
    double samples=0,resample_carry=0;uint64_t output_frames=0,underrun_frames=0,underrun_blocks=0;std::deque<XaBuffer> queue;
};
struct XaOp {
    uint32_t voice,group;std::function<void(XaVoice&)> apply;
};
struct XaEngine {bool init=false,running=false;uint32_t master=0,callback=0;std::deque<XaOp> pending;};
struct XaEvent {uint32_t owner,cb,slot,arg;bool engine,hasarg;};
std::mutex xa_mu;
std::map<uint32_t,XaEngine> xa_eng;
std::map<uint32_t,XaVoice> xa_voices;
std::deque<XaEvent> xa_events;
uint64_t xa_rendered=0,xa_audible=0,xa_dropped=0,xa_blocks=0,xa_callbacks=0,xa_submitted=0;
static bool xa_span(uint32_t p,uint32_t n){return p>=0x10000u&&gm_valid(p,n);}
static float xa_float(uint32_t bits){float f;memcpy(&f,&bits,4);return f;}
static void xa_putf(uint32_t p,float f){uint32_t b;memcpy(&b,&f,4);wr32(p,b);}
static XaEngine* xa_engine(X86*c){auto*o=com_this_arg(c,IF_SSSS_XA_ENGINE);if(!o)return nullptr;auto i=xa_eng.find(o->id);return i==xa_eng.end()?nullptr:&i->second;}
static XaVoice* xa_voice(X86*c){auto*o=com_this_arg(c);if(!o||o->kind!=K_SSSS_XA_VOICE)return nullptr;auto i=xa_voices.find(o->id);return i==xa_voices.end()?nullptr:&i->second;}
// All callers hold xa_mu. A nonzero operation set is NOT an error:
// the original game's shared ID is 0x7fffffff (PE data at 01b03a14).
// Changes become visible together at a mixer-block boundary after commit.
static uint32_t xa_defer(XaEngine&e,uint32_t id,XaVoice&v,uint32_t group,std::function<void(XaVoice&)> fn){
    if(group==0xffffffffu)return XA_BAD;
    if(!group||!e.running){fn(v);return 0;}
    if(e.pending.size()>=65536)return XA_OOM;
    try{e.pending.push_back({id,group,std::move(fn)});}catch(...){return XA_OOM;}
    return 0;
}
static uint32_t xa_voice_op(X86*c,XaVoice&v,uint32_t group,std::function<void(XaVoice&)> fn){
    auto*o=com_this_arg(c);auto e=xa_eng.find(v.owner);
    if(!o||e==xa_eng.end())return XA_BAD;
    return xa_defer(e->second,o->id,v,group,std::move(fn));
}
static unsigned xa_commit_ops(XaEngine&e,uint32_t group){
    unsigned n=0;
    for(auto it=e.pending.begin();it!=e.pending.end();){
        if(group&&it->group!=group){++it;continue;}
        auto v=xa_voices.find(it->voice);
        if(v!=xa_voices.end()){it->apply(v->second);++n;}
        it=e.pending.erase(it);
    }
    return n;
}
static void xa_event(uint32_t id,uint32_t cb,uint32_t slot,uint32_t arg,bool engine=false,bool hasarg=true){
    if(!cb)return;
    if(xa_events.size()>=8192){++xa_dropped;return;}
    xa_events.push_back({id,cb,slot,arg,engine,hasarg});
}
static void xa_downmix(unsigned n,unsigned ch,float&l,float&r){
    if(n==1){l=r=1;return;}
    l=r=0;
    if(ch==0)l=1;else if(ch==1)r=1;else if(ch==2)l=r=.70710678f;
    else if(ch==3)l=r=.25f;else if(ch%2==0)l=.70710678f;else r=.70710678f;
}
static float xa_sample(const uint8_t*p,unsigned tag,unsigned bits){
    if(tag==3){float v;memcpy(&v,p,4);return std::isfinite(v)?std::clamp(v,-16.f,16.f):0.f;}
    if(bits==8)return (int(*p)-128)/128.f;
    if(bits==16){int16_t v;memcpy(&v,p,2);return v/32768.f;}
    if(bits==24){int32_t v=int32_t(p[0])|(int32_t(p[1])<<8)|(int32_t(p[2])<<16);if(v&0x800000)v-=0x1000000;return v/8388608.f;}
    int32_t v;memcpy(&v,p,4);return float(double(v)/2147483648.);
}
static void xa_mix_voice(uint32_t id,XaVoice&v,const XaVoice&master,float*l,float*r,uint32_t frames,double rate){
    if(!v.started||!v.connected||v.master||rate<=0)return;
    const double step=double(v.rate)*v.ratio/rate;
    // Voice routing is constant over the mixer block (xa_mu is held).
    // Compute the channel-to-stereo coefficients once, not for each
    // source sample. The PCM interpolation and completion clock stay exact.
    float weight_l[8]={},weight_r[8]={};
    for(unsigned c=0;c<v.channels;++c){
        if(v.matrix_out){
            for(unsigned d=0;d<v.matrix_out;++d){
                float ml,mr;xa_downmix(v.matrix_out,d,ml,mr);
                const float coeff=v.matrix[c*v.matrix_out+d]*master.gains[d];
                weight_l[c]+=coeff*ml;weight_r[c]+=coeff*mr;
            }
        }else{
            float ml,mr;xa_downmix(v.channels,c,ml,mr);
            weight_l[c]=ml*master.gains[0];weight_r[c]=mr*master.gains[1];
        }
    }
    for(uint32_t i=0;i<frames;++i){
        while(!v.queue.empty()){
            auto&b=v.queue.front();
            if(v.resample_carry>0){b.pos+=v.resample_carry;v.resample_carry=0;}
            if(b.loops&&b.pos>=b.loop_end){b.pos=b.loop_start+(b.pos-b.loop_end);if(b.loops!=255)--b.loops;xa_event(id,v.callback,5,b.ctx);continue;}
            if(b.pos<b.end)break;
            const uint32_t ctx=b.ctx,flags=b.flags;const double excess=std::max(0.,b.pos-double(b.end));v.queue.pop_front();
            if(!v.queue.empty())v.queue.front().pos+=excess;else v.resample_carry=excess;
            xa_event(id,v.callback,4,ctx);
            if(flags&0x40u)xa_event(id,v.callback,2,0,false,false);
        }
        if(v.queue.empty())break;
        auto&b=v.queue.front();
        if(!b.began){b.began=true;xa_event(id,v.callback,3,b.ctx);}
        const uint32_t a=uint32_t(b.pos),z=std::min(a+1,b.end-1);
        const float frac=float(b.pos-a);
        float left=0,right=0;
        for(unsigned c=0;c<v.channels;++c){
            float next=b.pcm[size_t(z)*v.channels+c];
            if(a+1>=b.end&&!b.loops&&v.queue.size()>1){
                const auto&n=v.queue[1];if(n.pos<n.end)next=n.pcm[size_t(uint32_t(n.pos))*v.channels+c];
            }
            float val=(b.pcm[size_t(a)*v.channels+c]*(1-frac)+next*frac)*v.gains[c]*v.volume;
            left+=val*weight_l[c];right+=val*weight_r[c];
        }
        left*=master.volume;right*=master.volume;l[i]+=left;r[i]+=right;
        ++xa_rendered;if(std::abs(left)>0.00001f||std::abs(right)>0.00001f)++xa_audible;
        double consumed=step;if(!b.loops)consumed=std::min(consumed,double(b.end)-b.pos);
        b.pos+=step;v.samples+=consumed;
    }
    // Completion of the last sample belongs to this render block, not the
    // next guest poll; only emit it once the audio renderer consumed it.
    while(!v.queue.empty()&&!v.queue.front().loops&&v.queue.front().pos>=v.queue.front().end){
        auto b=std::move(v.queue.front());v.queue.pop_front();
        const double excess=std::max(0.,b.pos-double(b.end));if(!v.queue.empty())v.queue.front().pos+=excess;else v.resample_carry=excess;
        xa_event(id,v.callback,4,b.ctx);
        if(b.flags&0x40u)xa_event(id,v.callback,2,0,false,false);
    }
}
static void xa_render(float*l,float*r,uint32_t frames,double rate){
    std::lock_guard<std::mutex> lock(xa_mu);
    ++xa_blocks;
    for(auto&e:xa_eng)if(e.second.running&&e.second.master)xa_event(e.first,e.second.callback,0,0,true,false);
    for(auto&it:xa_voices){auto&v=it.second;auto e=xa_eng.find(v.owner);if(e==xa_eng.end()||!e->second.running||!v.started||v.master)continue;
        auto m=xa_voices.find(e->second.master);if(m==xa_voices.end())continue;
        // Report the actual missing bytes, not zero whenever any buffer exists.
        double available=0;
        for(const auto&b:v.queue){
            if(b.loops==255){available=1e30;break;}
            available+=std::max(0.,double(b.end)-b.pos)+double(b.loops)*double(b.loop_end-b.loop_start);
        }
        const double need=std::ceil(double(frames)*v.rate*v.ratio/rate);
        const uint32_t missing=uint32_t(std::max(0.,std::min(need,need-available)));
        xa_event(it.first,v.callback,0,missing*v.channels*(v.bits/8));
        const uint64_t before=xa_rendered;
        xa_mix_voice(it.first,v,m->second,l,r,frames,rate);
        if(v.connected){const uint64_t produced=xa_rendered-before;v.output_frames+=frames;
            if(produced<frames){v.underrun_frames+=frames-produced;++v.underrun_blocks;}}
        xa_event(it.first,v.callback,1,0,false,false);
    }
    for(auto&e:xa_eng)if(e.second.running&&e.second.master)xa_event(e.first,e.second.callback,1,0,true,false);
}
static void ssss_xa_pump(X86*c,unsigned budget=512){
    // Guest threads can hand off the scheduler baton from inside a callback.
    // A thread-local guard alone allows a second guest thread to drain out of order.
    static std::atomic_flag pumping=ATOMIC_FLAG_INIT;
    if(pumping.test_and_set(std::memory_order_acquire))return;
    struct Guard{std::atomic_flag&b;~Guard(){b.clear(std::memory_order_release);}} guard{pumping};
    for(unsigned i=0;i<budget;++i){
        XaEvent e{};
        {std::lock_guard<std::mutex> lock(xa_mu);if(xa_events.empty())break;e=xa_events.front();xa_events.pop_front();
            if(e.engine){auto it=xa_eng.find(e.owner);if(it==xa_eng.end()||it->second.callback!=e.cb)continue;}
            else{auto it=xa_voices.find(e.owner);if(it==xa_voices.end()||it->second.callback!=e.cb)continue;}}
        if(!xa_span(e.cb,4))continue;uint32_t vt=rd32(e.cb);if(!xa_span(vt,4*(e.slot+1)))continue;
        uint32_t fn=rd32(vt+4*e.slot);if(!xa_span(fn,1))continue;
        if(e.hasarg)guest_call(c,fn,e.cb,e.arg);else guest_call(c,fn,e.cb);
        {std::lock_guard<std::mutex> lock(xa_mu);++xa_callbacks;}
    }
    static uint64_t last=0,lastdrop=0,lastblocks=0;
    static unsigned pumps=0;
    std::lock_guard<std::mutex> lock(xa_mu);
    if(++pumps%240==1||xa_blocks-lastblocks>=240){
        lastblocks=xa_blocks;
        for(auto&it:xa_voices){auto&v=it.second;if(v.master)continue;
            auto e=xa_eng.find(v.owner);
            fprintf(stderr,"SSSS_XAUDIO_HEALTH voice=%u started=%u running=%u connected=%u queue=%zu samples=%llu volume=%.3f submitted=%llu blocks=%llu rendered=%llu audible=%llu callbacks=%llu pending=%zu\n",
                it.first,unsigned(v.started),unsigned(e!=xa_eng.end()&&e->second.running),unsigned(v.connected),v.queue.size(),(unsigned long long)v.samples,v.volume,
                (unsigned long long)xa_submitted,(unsigned long long)xa_blocks,(unsigned long long)xa_rendered,(unsigned long long)xa_audible,(unsigned long long)xa_callbacks,xa_events.size());
            fprintf(stderr,"SSSS_XAUDIO_TIMING voice=%u output_frames=%llu underrun_frames=%llu underrun_blocks=%llu mono_ns=%llu source_samples=%llu rate=%u ratio=%.6f\n",it.first,(unsigned long long)v.output_frames,(unsigned long long)v.underrun_frames,(unsigned long long)v.underrun_blocks,(unsigned long long)os_monotonic_ns(),(unsigned long long)v.samples,v.rate,double(v.ratio));
        }
    }
    if(xa_audible&&(!last||xa_audible-last>=480000)){last=xa_audible;fprintf(stderr,"SSSS_XAUDIO_PCM_RENDERED frames=%llu audible=%llu\n",(unsigned long long)xa_rendered,(unsigned long long)xa_audible);}
    if(xa_dropped!=lastdrop){lastdrop=xa_dropped;fprintf(stderr,"SSSS_XAUDIO_CALLBACK_QUEUE_OVERFLOW %llu\n",(unsigned long long)xa_dropped);}
}
static void xa_voice_destroy(ComObj*o){std::lock_guard<std::mutex> lock(xa_mu);auto i=xa_voices.find(o->id);if(i!=xa_voices.end()){auto e=xa_eng.find(i->second.owner);if(e!=xa_eng.end()){
    if(e->second.master==o->id)e->second.master=0;
    auto&q=e->second.pending;q.erase(std::remove_if(q.begin(),q.end(),[&](const XaOp&op){return op.voice==o->id;}),q.end());
}xa_voices.erase(i);}}
static void xa_engine_destroy(ComObj*o){
    std::vector<uint32_t> ids;
    {std::lock_guard<std::mutex> lock(xa_mu);xa_eng.erase(o->id);for(auto&v:xa_voices)if(v.second.owner==o->id)ids.push_back(v.first);}
    for(auto id:ids)if(auto*v=com_get(id))com_destroy(v);
}
static ComObj* xa_create(){auto*o=com_new(K_SSSS_XA_ENGINE);if(o){std::lock_guard<std::mutex> lock(xa_mu);xa_eng.emplace(o->id,XaEngine{});}return o;}
static void xa_init(X86*c){
    {std::lock_guard<std::mutex> lock(xa_mu);if(!xa_engine(c)||xa_engine(c)->init){com_ret(c,XA_BAD);return;}}
    if(!host_audio_set_xaudio_source(xa_render)){com_ret(c,XA_FAIL);return;}
    std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);if(!e){com_ret(c,XA_BAD);return;}e->init=e->running=true;
    fprintf(stderr,"SSSS_XAUDIO27_ENGINE_READY native PCM mixer\n");com_ret(c,0);
}
static void xa_count(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);uint32_t p=arg(c,1);if(!e||!xa_span(p,4)){com_ret(c,XA_BAD);return;}wr32(p,e->init?1:0);com_ret(c,0);}
static void xa_details(X86*c){
    std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);uint32_t p=arg(c,2);
    if(!e||!e->init||arg(c,1)||!xa_span(p,1068)){com_ret(c,XA_BAD);return;}
    memset(gm_ptr(p),0,1068);gm_put_wstr(p,"SSSS local output",256);gm_put_wstr(p+512,"Native stereo mixer",256);wr32(p+1024,15);
    uint32_t q=p+1028;wr16(q,0xfffe);wr16(q+2,2);wr32(q+4,48000);wr32(q+8,192000);wr16(q+12,4);wr16(q+14,16);wr16(q+16,22);wr16(q+18,16);wr32(q+20,3);
    const uint8_t pcm[]={1,0,0,0,0,0,0x10,0,0x80,0,0,0xaa,0,0x38,0x9b,0x71};memcpy(gm_ptr(q+24),pcm,16);com_ret(c,0);
}
static void xa_register_cb(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);uint32_t cb=arg(c,1);if(!e||!e->init||!xa_span(cb,4)||(e->callback&&e->callback!=cb)){com_ret(c,XA_BAD);return;}e->callback=cb;com_ret(c,0);}
static void xa_unregister_cb(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);if(e&&e->callback==arg(c,1))e->callback=0;}
static bool xa_route(const XaEngine&e,uint32_t p,bool&connected){
    connected=true;if(!p)return true;if(!xa_span(p,8))return false;unsigned n=rd32(p);if(!n){connected=false;return true;}uint32_t q=rd32(p+4);if(n!=1||!xa_span(q,8)||rd32(q))return false;
    auto*o=com_this(rd32(q+4),IF_SSSS_XA_MASTER);return o&&o->id==e.master;
}
static void xa_master(X86*c){
    uint32_t out=arg(c,1),channels=arg(c,2),rate=arg(c,3);
    if(!xa_span(out,4)){com_ret(c,XA_BAD);return;}wr32(out,0);if(!channels)channels=2;if(!rate)rate=48000;
    auto*o=com_this_arg(c,IF_SSSS_XA_ENGINE);
    if(!o||channels>8||rate<8000||rate>192000||arg(c,4)||arg(c,5)||arg(c,6)){com_ret(c,XA_BAD);return;}
    {std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);if(!e||!e->init||e->master){com_ret(c,XA_BAD);return;}}
    auto*v=com_new(K_SSSS_XA_VOICE);if(!v){com_ret(c,XA_OOM);return;}uint32_t view=com_view(v,IF_SSSS_XA_MASTER);if(!view){com_release(v);com_ret(c,XA_OOM);return;}
    {std::lock_guard<std::mutex> lock(xa_mu);XaVoice a;a.owner=o->id;a.master=true;a.channels=channels;a.rate=rate;xa_voices.emplace(v->id,std::move(a));xa_eng[o->id].master=v->id;}
    wr32(out,view);com_ret(c,0);
}
static void xa_source(X86*c){
    uint32_t out=arg(c,1),fmt=arg(c,2),cb=arg(c,5);
    if(!xa_span(out,4)){com_ret(c,XA_BAD);return;}wr32(out,0);
    auto*o=com_this_arg(c,IF_SSSS_XA_ENGINE);
    if(!o||!xa_span(fmt,18)||arg(c,7)||(cb&&!xa_span(cb,4))){com_ret(c,XA_BAD);return;}
    XaVoice a;a.owner=o->id;a.tag=rd16(fmt);a.channels=rd16(fmt+2);a.rate=rd32(fmt+4);a.bits=rd16(fmt+14);a.flags=arg(c,3);a.callback=cb;a.maxratio=xa_float(arg(c,4));
    if(a.tag==0xfffe){if(!xa_span(fmt,40)||rd16(fmt+16)<22){com_ret(c,XA_BAD);return;}a.tag=rd32(fmt+24);}
    if(a.channels<1||a.channels>8||a.rate<1000||a.rate>192000||!std::isfinite(a.maxratio)||a.maxratio<1||a.maxratio>16||
        !((a.tag==1&&(a.bits==8||a.bits==16||a.bits==24||a.bits==32))||(a.tag==3&&a.bits==32))||rd16(fmt+12)!=a.channels*(a.bits/8)){
        fprintf(stderr,"SSSS_XAUDIO_FORMAT_UNSUPPORTED tag=%u channels=%u bits=%u rate=%u\n",a.tag,a.channels,a.bits,a.rate);com_ret(c,XA_NI);return;}
    {std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);if(!e||!e->init||!e->master||!xa_route(*e,arg(c,6),a.connected)||xa_voices.size()>=256){com_ret(c,XA_BAD);return;}}
    auto*v=com_new(K_SSSS_XA_VOICE);if(!v){com_ret(c,XA_OOM);return;}uint32_t view=com_view(v,IF_SSSS_XA_SOURCE);if(!view){com_release(v);com_ret(c,XA_OOM);return;}
    static unsigned traces=0;if(traces++<16)fprintf(stderr,"SSSS_XAUDIO_SOURCE channels=%u bits=%u tag=%u rate=%u\n",a.channels,a.bits,a.tag,a.rate);
    {std::lock_guard<std::mutex> lock(xa_mu);xa_voices.emplace(v->id,std::move(a));}
    wr32(out,view);com_ret(c,0);
}
static void xa_start_engine(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);if(!e||!e->init){com_ret(c,XA_BAD);return;}e->running=true;com_ret(c,0);}
static void xa_stop_engine(X86*c){std::lock_guard<std::mutex> lock(xa_mu);if(auto*e=xa_engine(c)){xa_commit_ops(*e,0);e->running=false;}}
static void xa_commit(X86*c){
    std::lock_guard<std::mutex> lock(xa_mu);auto*e=xa_engine(c);uint32_t group=arg(c,1);
    if(!e||group==0xffffffffu){com_ret(c,XA_BAD);return;}
    unsigned n=xa_commit_ops(*e,group);static unsigned traces=0;
    if(n&&traces++<32)fprintf(stderr,"SSSS_XAUDIO_OPERATION_COMMIT group=%08x operations=%u\n",group,n);
    com_ret(c,0);
}
static void xa_debug(X86*c){(void)c;}
static void xa_voice_details(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t p=arg(c,1);if(v&&xa_span(p,12)){wr32(p,v->flags);wr32(p+4,v->channels);wr32(p+8,v->rate);}}
static void xa_output(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);if(!v||v->master){com_ret(c,XA_BAD);return;}auto e=xa_eng.find(v->owner);com_ret(c,e!=xa_eng.end()&&xa_route(e->second,arg(c,1),v->connected)?0:XA_NI);}
static void xa_effects(X86*c){uint32_t p=arg(c,1);com_ret(c,!p||(xa_span(p,8)&&rd32(p)==0)?0:XA_NI);}
static void xa_setvol(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);float x=xa_float(arg(c,1));if(!v||!std::isfinite(x)||std::abs(x)>16){com_ret(c,XA_BAD);return;}com_ret(c,xa_voice_op(c,*v,arg(c,2),[x](XaVoice&w){w.volume=x;}));}
static void xa_getvol(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t p=arg(c,1);if(v&&xa_span(p,4))xa_putf(p,v->volume);}
static void xa_setchannels(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);unsigned n=arg(c,1);uint32_t p=arg(c,2);if(!v||n!=v->channels||!xa_span(p,n*4)){com_ret(c,XA_BAD);return;}auto next=v->gains;for(unsigned i=0;i<n;++i){float x=xa_float(rd32(p+4*i));if(!std::isfinite(x)||std::abs(x)>16){com_ret(c,XA_BAD);return;}next[i]=x;}com_ret(c,xa_voice_op(c,*v,arg(c,3),[next](XaVoice&w){w.gains=next;}));}
static void xa_getchannels(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);unsigned n=arg(c,1);uint32_t p=arg(c,2);if(v&&n==v->channels&&xa_span(p,n*4))for(unsigned i=0;i<n;++i)xa_putf(p+4*i,v->gains[i]);}
static void xa_setmatrix(X86*c){
    std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);unsigned n=arg(c,2),m=arg(c,3);uint32_t p=arg(c,4);if(!v||v->master||n!=v->channels||!m||m>8||!xa_span(p,4*n*m)){com_ret(c,XA_BAD);return;}
    auto e=xa_eng.find(v->owner);auto*d=arg(c,1)?com_this(arg(c,1),IF_SSSS_XA_MASTER):nullptr;
    if(e==xa_eng.end()||(arg(c,1)&&(!d||d->id!=e->second.master))){com_ret(c,XA_BAD);return;}
    auto master=xa_voices.find(e->second.master);if(master==xa_voices.end()||m!=master->second.channels){com_ret(c,XA_BAD);return;}
    auto next=v->matrix;for(unsigned i=0;i<n*m;++i){float x=xa_float(rd32(p+4*i));if(!std::isfinite(x)||std::abs(x)>16){com_ret(c,XA_BAD);return;}next[i]=x;}com_ret(c,xa_voice_op(c,*v,arg(c,5),[next,m](XaVoice&w){w.matrix=next;w.matrix_out=m;}));
}
static void xa_getmatrix(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);unsigned n=arg(c,2),m=arg(c,3);uint32_t p=arg(c,4);if(!v||n!=v->channels||!m||m>8||!xa_span(p,n*m*4))return;for(unsigned i=0;i<n;++i)for(unsigned j=0;j<m;++j){float l,r;xa_downmix(n,i,l,r);xa_putf(p+4*(i*m+j),v->matrix_out==m?v->matrix[i*m+j]:m==2?(j?r:l):float(i==j));}}
static void xa_destroy(X86*c){auto*o=com_this_arg(c);if(o&&o->kind==K_SSSS_XA_VOICE)com_destroy(o);}
static void xa_start(X86*c){
    std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);
    if(!v||v->master||arg(c,1)){com_ret(c,XA_BAD);return;}
    uint32_t group=arg(c,2);
    com_ret(c,xa_voice_op(c,*v,group,[group](XaVoice&w){
        w.started=true;static unsigned trace=0;
        if(trace++<32)fprintf(stderr,"SSSS_XAUDIO_START group=%08x queue=%zu\n",group,w.queue.size());
    }));
}
static void xa_stop(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);if(!v||v->master||(arg(c,1)&~0x20u)){com_ret(c,XA_BAD);return;}com_ret(c,xa_voice_op(c,*v,arg(c,2),[](XaVoice&w){w.started=false;}));}
static void xa_submit(X86*c){
    std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t p=arg(c,1);
    if(!v||v->master||!xa_span(p,36)||arg(c,2)||v->queue.size()>=64){com_ret(c,XA_BAD);return;}
    uint32_t bytes=rd32(p+4),data=rd32(p+8),unit=v->channels*(v->bits/8);
    if(!bytes||bytes>8u*1024*1024||bytes%unit||!xa_span(data,bytes)){com_ret(c,XA_BAD);return;}
    XaBuffer b;b.frames=bytes/unit;b.begin=rd32(p+12);uint32_t count=rd32(p+16);b.loop_start=rd32(p+20);uint32_t loop=rd32(p+24);b.loops=rd32(p+28);b.ctx=rd32(p+32);b.flags=rd32(p);
    if(b.begin>=b.frames||count>b.frames-b.begin||b.loops>255||(b.flags&~0x40u)){com_ret(c,XA_BAD);return;}
    b.end=count?b.begin+count:b.frames;b.pos=b.begin;
    if(b.loops){if(b.loop_start>=b.end||loop>b.end-b.loop_start){com_ret(c,XA_BAD);return;}b.loop_end=loop?b.loop_start+loop:b.end;if(b.loop_end<=b.begin){com_ret(c,XA_BAD);return;}}
    size_t need=size_t(b.frames)*v->channels*sizeof(float),total=0;for(auto&x:xa_voices)for(auto&q:x.second.queue)total+=q.pcm.size()*sizeof(float);
    if(need>64u*1024*1024||total>64u*1024*1024-need){com_ret(c,XA_OOM);return;}
    try{b.pcm.resize(size_t(b.frames)*v->channels);const uint8_t*raw=gm_ptr(data);for(size_t i=0;i<b.pcm.size();++i)b.pcm[i]=xa_sample(raw+i*(v->bits/8),v->tag,v->bits);v->queue.push_back(std::move(b));}catch(...){com_ret(c,XA_OOM);return;}
    ++xa_submitted;
    static unsigned trace=0;if(trace++<16){
        float peak=0;for(float val:v->queue.back().pcm)peak=std::max(peak,std::abs(val));
        fprintf(stderr,"SSSS_XAUDIO_PCM_SUBMIT bytes=%u channels=%u rate=%u peak=%g started=%u\n",bytes,v->channels,v->rate,peak,unsigned(v->started));
    }com_ret(c,0);
}
static void xa_flush(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);auto*o=com_this_arg(c);if(!v||!o){com_ret(c,XA_BAD);return;}size_t keep=v->started&&!v->queue.empty()&&v->queue.front().began?1:0;while(v->queue.size()>keep){auto it=v->queue.begin()+keep;xa_event(o->id,v->callback,4,it->ctx);v->queue.erase(it);}if(!keep)v->resample_carry=0;com_ret(c,0);}
static void xa_discontinuity(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);if(!v){com_ret(c,XA_BAD);return;}if(!v->queue.empty())v->queue.back().flags|=0x40;com_ret(c,0);}
static void xa_exitloop(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);if(!v||v->master){com_ret(c,XA_BAD);return;}com_ret(c,xa_voice_op(c,*v,arg(c,1),[](XaVoice&w){if(!w.queue.empty())w.queue.front().loops=0;}));}
static void xa_state(X86*c){
    // The actual game polls GetState on its audio worker even during a slow
    // graphics frame. Deliver queued callbacks here as well as at Present.
    // Never invoke guest code on the native audio callback thread.
    bool pending=false;{std::lock_guard<std::mutex> lock(xa_mu);pending=!xa_events.empty();}
    if(pending)ssss_xa_pump(c,64);
    std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t p=arg(c,1);if(!v||!xa_span(p,16))return;wr32(p,v->queue.empty()?0:v->queue.front().ctx);wr32(p+4,uint32_t(v->queue.size()));uint64_t n=uint64_t(v->samples);wr32(p+8,uint32_t(n));wr32(p+12,uint32_t(n>>32));}
static void xa_ratio(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);float n=xa_float(arg(c,1));if(!v||!std::isfinite(n)||n<1.f/1024||n>v->maxratio){com_ret(c,XA_BAD);return;}com_ret(c,xa_voice_op(c,*v,arg(c,2),[n](XaVoice&w){w.ratio=n;}));}
static void xa_getratio(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t p=arg(c,1);if(v&&xa_span(p,4))xa_putf(p,v->ratio);}
static void xa_rate(X86*c){std::lock_guard<std::mutex> lock(xa_mu);auto*v=xa_voice(c);uint32_t n=arg(c,1);if(!v||!v->queue.empty()||n<1000||n>192000){com_ret(c,XA_BAD);return;}v->rate=n;com_ret(c,0);}
#define XA_BASE \
 {"GetVoiceDetails",2,xa_voice_details},{"SetOutputVoices",2,xa_output},{"SetEffectChain",2,xa_effects}, \
 {"EnableEffect",3,com_stub_notimpl},{"DisableEffect",3,com_stub_notimpl},{"GetEffectState",3,com_stub_notimpl}, \
 {"SetEffectParameters",5,com_stub_notimpl},{"GetEffectParameters",4,com_stub_notimpl}, \
 {"SetFilterParameters",3,com_stub_notimpl},{"GetFilterParameters",2,com_stub_notimpl}, \
 {"SetOutputFilterParameters",4,com_stub_notimpl},{"GetOutputFilterParameters",3,com_stub_notimpl}, \
 {"SetVolume",3,xa_setvol},{"GetVolume",2,xa_getvol},{"SetChannelVolumes",4,xa_setchannels},{"GetChannelVolumes",3,xa_getchannels}, \
 {"SetOutputMatrix",6,xa_setmatrix},{"GetOutputMatrix",5,xa_getmatrix},{"DestroyVoice",1,xa_destroy}
static const ComMethod xa_master_methods[]={XA_BASE};
static const ComMethod xa_source_methods[]={XA_BASE,{"Start",3,xa_start},{"Stop",3,xa_stop},{"SubmitSourceBuffer",3,xa_submit},
    {"FlushSourceBuffers",1,xa_flush},{"Discontinuity",1,xa_discontinuity},{"ExitLoop",2,xa_exitloop},{"GetState",2,xa_state},
    {"SetFrequencyRatio",3,xa_ratio},{"GetFrequencyRatio",2,xa_getratio},{"SetSourceSampleRate",2,xa_rate}};
#undef XA_BASE
static const ComMethod xa_engine_methods[]={
    {"QueryInterface",3,com_QueryInterface},{"AddRef",1,com_AddRef},{"Release",1,com_Release},
    {"GetDeviceCount",2,xa_count},{"GetDeviceDetails",3,xa_details},{"Initialize",3,xa_init},
    {"RegisterForCallbacks",2,xa_register_cb},{"UnregisterForCallbacks",2,xa_unregister_cb},{"CreateSourceVoice",8,xa_source},
    {"CreateSubmixVoice",8,com_stub_notimpl},{"CreateMasteringVoice",7,xa_master},{"StartEngine",1,xa_start_engine},
    {"StopEngine",1,xa_stop_engine},{"CommitChanges",2,xa_commit},{"GetPerformanceData",2,com_stub_notimpl},{"SetDebugConfiguration",3,xa_debug}
};
static void ssss_xa_register(){
    static_assert(K_SSSS_CTAB<K_SSSS_XA_ENGINE&&K_SSSS_XA_ENGINE<K_SSSS_XA_VOICE&&K_SSSS_XA_VOICE+1==K_SSSS_COM_KIND_COUNT,"COM kind order/capacity");
    static_assert(sizeof xa_source_methods/sizeof xa_source_methods[0]==29,"XAudio2.7 source ABI");
    static const uint8_t cls[]={0x85,0x86,0x50,0x5a,0x54,0xa2,0xba,0x4f,0x9b,0x82,0x9a,0x24,0xb0,0x03,0x06,0xaf};
    static const uint8_t dbg[]={0x35,0xea,0x05,0xdb,0x29,0x03,0x4b,0x4d,0xa5,0x3a,0x6d,0xea,0xd0,0x3d,0x38,0x52};
    static const uint8_t iid[]={0x58,0x1f,0xcf,0x8b,0xe7,0x9f,0x83,0x45,0x8a,0xc6,0xe2,0xad,0xc4,0x65,0xc8,0xbb};
    com_define(IF_SSSS_XA_ENGINE,"xaudio2_7.dll","IXAudio2",xa_engine_methods,std::size(xa_engine_methods));
    com_define(IF_SSSS_XA_MASTER,"xaudio2_7.dll","IXAudio2MasteringVoice",xa_master_methods,std::size(xa_master_methods));
    com_define(IF_SSSS_XA_SOURCE,"xaudio2_7.dll","IXAudio2SourceVoice",xa_source_methods,std::size(xa_source_methods));
    com_bind(IF_SSSS_XA_ENGINE,K_SSSS_XA_ENGINE);com_bind(IF_SSSS_XA_MASTER,K_SSSS_XA_VOICE);com_bind(IF_SSSS_XA_SOURCE,K_SSSS_XA_VOICE);
    com_register_iid(IF_SSSS_XA_ENGINE,iid);com_register_class(cls,"XAudio2.7",IF_SSSS_XA_ENGINE,xa_create);
    com_register_class(dbg,"XAudio2.7 Debug",IF_SSSS_XA_ENGINE,xa_create);
    com_set_destructor(K_SSSS_XA_ENGINE,xa_engine_destroy);com_set_destructor(K_SSSS_XA_VOICE,xa_voice_destroy);
}
static void ssss_xa_reset(){
    host_audio_set_xaudio_source(nullptr);std::lock_guard<std::mutex> lock(xa_mu);xa_eng.clear();xa_voices.clear();xa_events.clear();xa_rendered=xa_audible=xa_dropped=xa_blocks=xa_callbacks=xa_submitted=0;
}
}
bool ssss_xaudio_selftest(){
    // Real COM registry exercise at the new kind boundary, not a mock.
    // Verify that old graphics kinds still bind and invalid kinds do not.
    if(!com_iface_binds(IF_D3DSTATEBLOCK9,K_SSSS_STATEBLOCK)||
       !com_iface_binds(IF_SSSS_CTAB,K_SSSS_CTAB)||
       !com_iface_binds(IF_D3DSWAPCHAIN9,K_D3D9SWAP)||
       !com_iface_binds(IF_SSSS_XA_ENGINE,K_SSSS_XA_ENGINE)||
       !com_iface_binds(IF_SSSS_XA_SOURCE,K_SSSS_XA_VOICE)||
       !com_iface_binds(IF_SSSS_XA_MASTER,K_SSSS_XA_VOICE)||
       com_iface_binds(IF_SSSS_XA_ENGINE,K_SSSS_XA_VOICE)||
       com_iface_binds(IF_SSSS_XA_SOURCE,static_cast<ComKind>(K_SSSS_COM_KIND_COUNT))||
       com_iface_binds(IF_SSSS_XA_SOURCE,static_cast<ComKind>(65535)))return false;
    auto*obj=com_new(K_SSSS_XA_VOICE);
    if(!obj)return false;
    const uint32_t id=obj->id;
    {std::lock_guard<std::mutex> lock(xa_mu);xa_voices.emplace(id,XaVoice{});}
    uint32_t view=com_view(obj,IF_SSSS_XA_SOURCE);
    bool good=view&&com_this(view,IF_SSSS_XA_SOURCE)==obj;
    com_release(obj);
    std::lock_guard<std::mutex> lock(xa_mu);
    if(!good||xa_voices.count(id)||com_get(id))return false;
    fprintf(stderr,"SSSS_COM_VOICE_LIFETIME_OK kind=%u capacity=%u\n",unsigned(K_SSSS_XA_VOICE),unsigned(K_SSSS_COM_KIND_COUNT));
    // Exercise actual deferred start/volume/frequency semantics and group
    // isolation, including the original PE's operation set.
    {
        XaEngine e;e.running=true;constexpr uint32_t group=0x7fffffffu;
        auto inserted=xa_voices.emplace(0xfffffff0u,XaVoice{});
        if(!inserted.second)return false;
        XaVoice&v=inserted.first->second;
        bool ok=xa_defer(e,0xfffffff0u,v,group,[](XaVoice&w){w.started=true;})==0&&
                xa_defer(e,0xfffffff0u,v,group,[](XaVoice&w){w.volume=.5f;})==0&&
                xa_defer(e,0xfffffff0u,v,42,[](XaVoice&w){w.ratio=1.5f;})==0&&
                !v.started&&v.volume==1.f&&v.ratio==1.f&&
                xa_commit_ops(e,group)==2&&v.started&&v.volume==.5f&&v.ratio==1.f&&
                xa_commit_ops(e,0)==1&&v.ratio==1.5f&&e.pending.empty()&&
                xa_defer(e,0xfffffff0u,v,0xffffffffu,[](XaVoice&w){w.started=false;})==XA_BAD&&v.started;
        xa_voices.erase(inserted.first);if(!ok)return false;
        fprintf(stderr,"SSSS_XAUDIO_OPERATION_SET_TEST_OK group=7fffffff\n");
    }
    const uint8_t pcm[]={0x00,0x40,0x00,0xc0};if(xa_sample(pcm,1,16)!=.5f||xa_sample(pcm+2,1,16)!=-.5f)return false;
    XaVoice v,m;v.started=true;XaBuffer b;b.frames=b.end=2;b.pcm={.5f,-.25f,.25f,-.5f};v.queue.push_back(b);float l[2]={},r[2]={};
    const uint64_t saved=xa_rendered,audible=xa_audible;xa_mix_voice(0,v,m,l,r,2,48000);xa_rendered=saved;xa_audible=audible;
    if(!(v.queue.empty()&&v.samples==2&&l[0]==.5f&&r[0]==-.25f&&l[1]==.25f&&r[1]==-.5f))return false;
    // Original game supplies 800-frame packets while the device asks 1024.
    // Assert continuity across packet boundaries, without stretching silence.
    XaVoice stream;stream.started=true;stream.channels=6;
    for(unsigned j=0;j<3;++j){XaBuffer pkt;pkt.frames=pkt.end=800;pkt.pcm.resize(4800,.125f);stream.queue.push_back(std::move(pkt));}
    float left[1024]={},right[1024]={};
    const uint64_t base=xa_rendered,base_audible=xa_audible;
    xa_mix_voice(0,stream,m,left,right,1024,48000);
    bool ok=xa_rendered-base==1024&&stream.samples==1024&&stream.queue.size()==2&&stream.queue.front().pos==224;
    for(unsigned i=0;i<1024;++i)ok=ok&&left[i]>0&&right[i]>0;
    xa_rendered=base;xa_audible=base_audible;
    if(ok)fprintf(stderr,"SSSS_XAUDIO_800_TO_1024_CONTINUITY_OK\n");
    XaVoice frac;frac.started=true;frac.ratio=1.5f;
    for(unsigned j=0;j<2;++j){XaBuffer pkt;pkt.frames=pkt.end=4;for(unsigned i=0;i<4;++i){float value=float(j*4+i)*.1f;pkt.pcm.push_back(value);pkt.pcm.push_back(value);}frac.queue.push_back(std::move(pkt));}
    float fl[5]={},fr[5]={};xa_mix_voice(0,frac,m,fl,fr,5,48000);
    for(unsigned i=0;i<5;++i)ok=ok&&std::abs(fl[i]-float(i)*.15f)<.00001f&&std::abs(fr[i]-fl[i])<.00001f;
    ok=ok&&frac.queue.size()==1&&std::abs(frac.queue.front().pos-3.5)<.00001;
    xa_rendered=base;xa_audible=base_audible;
    if(ok)fprintf(stderr,"SSSS_XAUDIO_FRACTIONAL_PACKET_CONTINUITY_OK\n");
    return ok;
}
