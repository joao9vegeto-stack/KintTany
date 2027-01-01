"""Build 50. Apply after the existing device and dispatch overlays."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Battle runtime seam {a[:95]}: {s.count(a)}")
    return s.replace(a,b,1)

def kit(k):
    dx=k/"dx"
    for name in ("battle-hud.inc","intro-audio.h","battle-audio.inc"):
        shutil.copyfile(H/name,dx/name)
    p=dx/"ssss_xaudio27.inc"
    s='#include "intro-audio.h"\n#include <cstdlib>\n'+p.read_text()
    a='static void xa_render(float*l,float*r,uint32_t frames,double rate){'
    s=rep(s,a,'#include "battle-audio.inc"\n'+a)
    a='        const double need=std::ceil(double(frames)*v.rate*v.ratio/rate);'
    s=rep(s,a,'''        const unsigned pull=intro_audio.required(frames,intro_clock.rate);
        const bool stretch=intro_clock.rate<1.f&&rate==48000.&&v.rate==48000&&v.connected&&
           v.channels==6&&v.bits==32&&v.tag==3&&v.ratio==1.f&&
           (!intro_voice||intro_voice==it.first)&&(intro_voice||available>=pull);
        const double need=stretch?double(pull):std::ceil(double(frames)*v.rate*v.ratio/rate);''')
    a='''        xa_mix_voice(it.first,v,m->second,l,r,frames,rate);
        if(v.connected){const uint64_t produced=xa_rendered-before;v.output_frames+=frames;
            if(produced<frames){v.underrun_frames+=frames-produced;++v.underrun_blocks;}}'''
    s=rep(s,a,r'''        unsigned wanted=frames;
        // Only the observed game master feed. Guest callbacks still follow consumed PCM.
        if(stretch){
            intro_voice=it.first;
            wanted=intro_audio.mix(l,r,frames,intro_clock.rate,[&](float*a,float*b,int n){
                xa_mix_voice(it.first,v,m->second,a,b,unsigned(n),rate);
            });
            intro_input+=wanted;intro_output+=frames;
        }else{
            if(intro_voice==it.first){intro_voice=0;intro_audio.reset();}
            xa_mix_voice(it.first,v,m->second,l,r,frames,rate);
        }
        if(v.connected){const uint64_t produced=xa_rendered-before;v.output_frames+=frames;
            if(produced<wanted){v.underrun_frames+=wanted-produced;++v.underrun_blocks;}}''')
    a='static void xa_voice_destroy(ComObj*o){std::lock_guard<std::mutex> lock(xa_mu);'
    s=rep(s,a,a+'if(intro_voice==o->id){intro_voice=0;intro_audio.reset();}')
    a='static void xa_flush(X86*c){std::lock_guard<std::mutex> lock(xa_mu);'
    s=rep(s,a,a+'if(intro_voice&&com_this_arg(c)&&intro_voice==com_this_arg(c)->id){intro_voice=0;intro_audio.reset();}')
    a='xa_eng.clear();xa_voices.clear();xa_events.clear();'
    s=rep(s,a,a+'intro_voice=0;intro_audio.reset();intro_clock={};intro_input=intro_output=0;')
    a='    XaVoice frac;frac.started=true;frac.ratio=1.5f;'
    s=rep(s,a,r'''    {
        XaVoice six;six.started=true;six.channels=6;
        for(unsigned j=0;j<4;++j){XaBuffer pkt;pkt.frames=pkt.end=800;pkt.pcm.resize(4800,.125f);six.queue.push_back(std::move(pkt));}
        ssss_intro::Stretch fx;
        for(unsigned pass=0;pass<4;++pass){
            float a[512]{},b[512]{};
            const unsigned expected=fx.required(512,.5f);
            const unsigned actual=fx.mix(a,b,512,.5f,[&](float*l0,float*r0,int count){
                xa_mix_voice(0,six,m,l0,r0,unsigned(count),48000);
            });
            ok=ok&&expected==actual;
            for(unsigned j=0;j<512;++j)ok=ok&&a[j]>0&&b[j]>0;
        }
        ok=ok&&six.samples==2304&&six.queue.size()==2&&six.queue.front().pos==704;
        xa_rendered=base;xa_audible=base_audible;
        if(ok)fprintf(stderr,"SSSS_XAUDIO_INTRO_6CH_OK\n");
    }
'''+a)
    s+='\nvoid ssss_intro_present(bool intro,uint64_t wait_ns){intro_tick(intro,wait_ns);}\n'
    p.write_text(s)
    p=dx/"d3d9.cpp"
    s='#include "../platform/os.h"\n'+p.read_text()
    a='static void ssss_present_device(X86 *c,ComObj *dev) {'
    s=rep(s,a,'namespace ssss_hud { static bool end(); }\nextern void ssss_intro_present(bool,uint64_t);\n'+a)
    a='        host_d9_present(bb->id, bb->width, bb->height);'
    s=rep(s,a,'        uint64_t start_present=os_monotonic_ns();\n'+a+
          '\n        ssss_intro_present(ssss_hud::end(),os_monotonic_ns()-start_present);')
    a='// Uploads every slot the game changed since the GPU last saw it.'
    s=rep(s,a,'#include "battle-hud.inc"\n'+a)
    trace=(H/"source-trace.inc").read_text().replace('    if(!src)return;', '    if((phase==1||phase==3)&&gpu_on())gpu_sync(tex);\n    if(!src)return;')
    s=rep(s,'#include "battle-hud.inc"','#include "battle-hud.inc"\n'+trace)
    a='    uint32_t view_ = d9_api_view(tex, IF_D3DTEXTURE9);'
    s=rep(s,a,a+'\n    ssss_source_trace(c,tex,0);')
    a='void Dev_SetTexture(X86 *c) {\n    ComObj *dev = this_device9(c);\n    ComObj *tex = com_this(arg(c, 2));'
    s=rep(s,a,a+'\n    ssss_source_trace(c,tex,2);')
    a='    if(info){\n        const uint32_t fields[]={d.w,d.h,1,d.mips,d.fmt,Cube?5u:3u,4};'
    s=rep(s,a,'    if(!Cube)ssss_source_trace(c,tex,1,src);\n'+a)
    a='    ssss_surface_unlock(c,texture_level(com_this_arg(c),arg(c,1)));'
    s=rep(s,a,a+'\n    ssss_source_trace(c,com_this_arg(c),3);')
    a='void d3d9_reset() {'
    s=rep(s,a,a+'\n    ssss_hud::state()=ssss_hud::State{};')
    a='    host_d9_draw(&d);\n    ssss_mark_draw_writes(dev,pl);\n}\n\n// Hands one draw to the CPU'
    s=rep(s,a,'    ssss_hud::observe(d);\n    if(ssss_hud::state().face){ssss_face_seen(ssss_hud::state().face,ssss_hud::state().face_x);ssss_hud::state().face=0;}\n'+a)
    p.write_text(s)

    p=dx/"d3dx9.cpp"
    s='#include "../platform/os.h"\n'+p.read_text()
    a='void Fx_SetTexture(X86 *c) {'
    s=rep(s,a,(H/"source-trace.inc").read_text()+'\n'+a)
    a='    ComObj *tex = arg(c, 2) ? com_this(arg(c, 2)) : nullptr;'
    s=rep(s,a,a+'\n    ssss_source_trace(c,tex,4);')
    p.write_text(s)
    p=k/"host/gpu/metal/d3d9_metal.mm"
    s=p.read_text()
    # Sprite.vs sends c41.x to t2.x. Its paired pixel shader selects DEF
    # c0.x=1 for t2.x==0 and returns tx0 without ever evaluating tx11.
    a='        const uint32_t feedback_mask=uint32_t(pp.sampler_mask);'
    s=rep(s,a,r'''        uint32_t feedback_mask=uint32_t(pp.sampler_mask);
        if(vs_key==0xb8fdd0223c4fd49dull&&ps_key==0xfffd2936117f9729ull&&
           d.vconst&&d.vconst_count>41&&d.vconst[41*4]==0.f&&
           d.sampler_texture[11]&&d.sampler_texture[11]==active_target.color[0].id){
            feedback_mask&=~(1u<<11);
            ++ssss_blits_saved_;
        }''')
    a='        end_pass();begin_frame();\n        if(!t.feedback_texture){'
    s=rep(s,a,'        ++ssss_blits_;\n'+a)
    a='    uint64_t ssss_hud_frame_=0;'
    s=rep(s,a,'    uint64_t ssss_blits_=0,ssss_blits_saved_=0;\n'+a)
    a='        const uint64_t gpu_us = gpu_us_.exchange(0);'
    s=rep(s,a,a+r'''
        fprintf(stderr,"SSSS_FEEDBACK frames=%llu copied=%llu avoided=%llu\n",
            (unsigned long long)frames,(unsigned long long)ssss_blits_,(unsigned long long)ssss_blits_saved_);
        ssss_blits_=ssss_blits_saved_=0;''')
    p.write_text(s)
    p=k/"host/gpu/d3d9_host.cpp"
    s=p.read_text()
    a='            if (serial && serial == last.serial && memcmp(b.bytes.data()+last.at,regs,bytes)==0) {'
    b='            const bool compare = true; // compare actual register contents even if serial is stale'
    s=rep(s,s[s.index(a):s.index(b)],'')
    s=rep(s,'    const bool exact_state=b.state_version&&b.state_at+',
          '    const bool exact_state=!conservative&&draw->state_version==b.state_version&&b.state_version&&b.state_at+')
    p.write_text(s)
    # std::map nodes remain stable on insert and updates are in place.
    # Retain the exact current function comparison and all platform checks.
    p=k/"runtime/imports.cpp";s=p.read_text()
    if 'registry().erase(' in s or 'registry().clear(' in s:raise RuntimeError("registry lifetime changed")
    s=rep(s,'struct Tramp {','struct Tramp {\n    const ImportShim *ssss_registered=nullptr;')
    a='        if (!t.fn)\n            t.fn = ri->second.fn;'
    s=rep(s,a,'        t.ssss_registered=&ri->second;\n'+a)
    p.write_text(s)
    p=H.parent/"ssss-host/integrate.py";s=p.read_text()
    a='    auto it=registry().find(key_of(t.dll.c_str(),t.name.c_str()));'
    s=rep(s,a,'    if(t.ssss_registered)return t.ssss_registered->fn==t.fn?1:2;\n'+a)
    compile(s,str(p),"exec");p.write_text(s)
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    a="uint32_t guest_block(const char *why) {"
    s=rep(s,a,(H/"thread-cost.inc").read_text()+"\n"+a)
    a="    sched_run_others_locked(me->index, why);"
    s=rep(s,a,"    const uint64_t blocked_at=os_monotonic_ns();\n    const unsigned reason_handle=me->wait_kind==W_OBJECTS&&me->wait_n?me->wait_h[0]:0;\n"+a)
    a="    uint32_t r = me->wait_result;\n    g_sched_m.unlock();"
    s=rep(s,a,a+"\n    ssss_wait_cost.record(me->id,blocked_at,false,reason_handle);")
    a="    bool moved = next != NO_THREAD && next != me->index;"
    s=rep(s,a,a+"\n    const uint64_t handoff_at=moved?os_monotonic_ns():0;")
    a="    if (moved && g_exit_requested)"
    s=rep(s,a,"    if(moved)ssss_wait_cost.record(me->id,handoff_at,true,0);\n"+a)
    p.write_text(s)
    print("SSSS_BATTLE_RUNTIME_READY",flush=True)

def native(root):
    p=root/"ssss-host/aot_bridge.c";s=p.read_text()
    a='    ssss_native_checkpoint(a,c->fs_base);'
    # Reuse the fault sequence already incremented on all native entries.
    # Nested entries still pass the original eligibility checks in the bridge.
    s=rep(s,a,'    if((ssss_fault_seq&63u)==0)ssss_native_checkpoint(a,c->fs_base);')
    a='    if(ssss_host_is_import(a)){'
    # The original 32-bit PE lives below 0x03000000. Trampolines always
    # start above this region; enforce that invariant in the host TU.
    if s.count(a)!=2:raise RuntimeError("import branches changed")
    s=s.replace(a,'    if(a>=0x03000000u&&ssss_host_is_import(a)){')
    shutil.copyfile(H/"guest-sort.h",p.parent/"guest-sort.h")
    a="void dispatch(CPU*c,uint32_t a){"
    s=rep(s,a,'#include "guest-sort.h"\n'+a)
    a="    case 0x004fc960u:"
    s=rep(s,a,"    case 0x004ad840u: if(ssss_sort_call(c,a))return;break;\n"+a)
    # On Darwin, each separate TLS symbol requires a TLV resolver.
    a="static _Thread_local uint32_t ssss_dispatch_slots[SSSS_DISPATCH_SLOTS];"
    s=rep(s,"typedef struct {uint32_t target,esp,ecx,fs;} SsssFaultRecord;\nstatic _Thread_local SsssFaultRecord ssss_fault_ring[32];\nstatic _Thread_local uint32_t ssss_fault_seq;","")
    s=rep(s,a,"""typedef struct {uint32_t target,esp,ecx,fs;} SsssFaultRecord;
static _Thread_local struct {
    uint32_t seq;
    SsssFaultRecord ring[32];
    uint32_t slots[SSSS_DISPATCH_SLOTS];
} ssss_tls;
#define ssss_fault_seq ssss_tls.seq
#define ssss_fault_ring ssss_tls.ring
#define ssss_dispatch_slots ssss_tls.slots""")
    p.write_text(s)
    p=root/"ssss-host/host_bridge.cpp";s=p.read_text()
    s=rep(s,'       (++native_polls&63u)!=0||!sched_is_guest_thread())return;',
          '       !sched_is_guest_thread())return;\n    native_polls+=64;')
    a='extern "C" int ssss_host_is_import(uint32_t a){'
    s=rep(s,a,'static_assert(GUEST_SHIM_BASE>=0x03000000u,"native import fast path overlaps trampoline layout");\n'+a)
    # Keep a stable value copy in the diagnostic ring, without printf formatting per import.
    a='const char*n=imports_describe(target);snprintf(r.name,sizeof r.name,"%s",n?n:"unknown");'
    s=rep(s,a,'const char*n=imports_describe(target);if(!n)n="unknown";size_t len=strnlen(n,sizeof(r.name)-1);memcpy(r.name,n,len);r.name[len]=0;')
    # Counts are sampled dispatch arrivals, no longer exact eligible calls.
    s=rep(s,'fs=%08x calls=%llu','fs=%08x estimated_calls=%llu')
    p.write_text(s)
    print("SSSS_BATTLE_DISPATCH_READY",flush=True)
