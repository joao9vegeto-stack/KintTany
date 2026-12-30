// Dedicated real-GPU regression host. Real virtual-pad input only; no
// simulation, guest memory edits or synthetic pictures.
// D3D9 readback evidence is produced only by the shared d3d9_host.cpp.
#include "boot.h"
#include "audio.h"
#include "d3d_render.h"
#include "gpu/gpu_factory.h"
#include "present.h"
#include "input.h"
#include "controls/vpad.h"
extern "C" int ssss_navigation_ready(void);
#include "../runtime/display_seam.h"
#include "../runtime/loader.h"
#include "../runtime/win32.h"
#include "../dx/host_api.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
namespace {
constexpr int screen_w=1280,screen_h=720;
int mode_w=screen_w,mode_h=screen_h,mode_bpp=32;
constexpr double audio_rate=48000.0;
uint64_t rendered_audio=0;
bool offline_audio=false;
int replay_step=-1;
double replay_start=-1;

void pump_audio(){
    if(!offline_audio)return;
    const double elapsed=boot_elapsed();
    if(elapsed<=0)return;
    const uint64_t want=uint64_t(elapsed*audio_rate);
    if(want<=rendered_audio)return;
    uint64_t behind=want-rendered_audio;
    constexpr uint64_t catch_up=12000;
    if(behind>catch_up){
        host_audio_offline_skip(uint32_t(behind-catch_up));
        rendered_audio+=behind-catch_up;
        behind=catch_up;
    }
    float peak=0;
    // Use the same real mixer and cursor progression as the generic headless host.
    const uint32_t got=host_audio_offline_render(uint32_t(behind),&peak);
    rendered_audio+=got?got:behind;
}
// Exercise the same real virtual XInput path as the iPhone. No game memory
// edits or forced scene state. A timed probe is NOT proof of reaching battle.
void replay_pad(){
    if(!ssss_navigation_ready())return;
    const double t=boot_elapsed();
    if(replay_start<0){replay_start=t;fprintf(stderr,"SSSS_NAVIGATION_REPLAY_BEGIN\n");fflush(stderr);}
    struct Action{double at;uint16_t buttons;uint8_t hat;};
    static const Action actions[]={
        {3,controls::kPadCross,0},
        {8,0,controls::kHatRight},
        {11,0,controls::kHatRight},
        {15,controls::kPadCross,0},
        {21,controls::kPadCross,0},
        {27,controls::kPadCross,0},
        {33,controls::kPadCross,0},
        {40,controls::kPadCross,0},
        {47,controls::kPadCross,0},
        {54,controls::kPadCross,0},
        {61,controls::kPadCross,0}
    };
    controls::PadState state{};
    int step=-1;
    for(unsigned i=0;i<sizeof(actions)/sizeof(actions[0]);++i)
        if(t-replay_start>=actions[i].at&&t-replay_start<actions[i].at+0.35){
            state.buttons=actions[i].buttons;state.hat=actions[i].hat;step=int(i);
        }
    if(step>=0&&step!=replay_step){
        replay_step=step;fprintf(stderr,"SSSS_NAVIGATION_REPLAY_STEP %d buttons=%u hat=%u\n",step,unsigned(state.buttons),unsigned(state.hat));fflush(stderr);
    }
    controls::vpad().set_source(controls::kPadSourceTouch,state);
    static bool done=false;
    if(!done&&t-replay_start>=66){
        done=true;fprintf(stderr,"SSSS_NAVIGATION_REPLAY_DONE last_step=%d\n",replay_step);fflush(stderr);
    }
}
void tick(){
    if(!boot_on_run_thread())return;
    pump_audio();
    replay_pad();
    boot_present_windows();
    if(boot_elapsed()>300.0&&!boot_close_requested())
        boot_request_close("dedicated Metal observation deadline");
}
int idle_wait(double){
    uint64_t before=rendered_audio;
    pump_audio();
    return rendered_audio!=before?1:0;
}
void report(FILE*out,bool abnormal){
    fprintf(out,"SSSS_DEDICATED_HOST_EXIT abnormal=%d elapsed=%.3f reason=%s\n",
            int(abnormal),boot_elapsed(),boot_stop_reason());
    boot_print_exit_code(out);
    boot_print_dx_objects(out);
    boot_print_undeliverable(out);
    fflush(out);
}
}
extern "C" void host_present_mode(int*w,int*h,int*bpp){
    if(w)*w=mode_w;if(h)*h=mode_h;if(bpp)*bpp=mode_bpp;
}
extern "C" void host_set_display_mode(int w,int h,int bpp){
    mode_w=w;mode_h=h;mode_bpp=bpp;
    fprintf(stderr,"SSSS_DEDICATED_DISPLAY_MODE %dx%d bpp=%d\n",w,h,bpp);
}
extern "C" void host_present(const void*pixels,int w,int h,int bpp,const uint32_t*palette,int pitch){
    // CPU/GDI presentation is not accepted as evidence of D3D9 Metal output.
    // The shared D3D9 backend independently records actual GPU readbacks.
    if(bpp==8||bpp==16)boot_note_primary_present();
    boot_clock_advance();
    if(!pixels||w<=0||h<=0||w>8192||h>8192||
       (bpp!=8&&bpp!=16&&bpp!=32)||pitch<w*(bpp/8)||(bpp==8&&!palette))return;
    std::vector<uint8_t> rgba(size_t(w)*size_t(h)*4);
    const uint8_t*src=static_cast<const uint8_t*>(pixels);
    if(bpp==8)host_present_expand_indexed(src,w,h,pitch,palette,rgba.data());
    else if(bpp==16)host_present_expand_rgb565(src,w,h,pitch,rgba.data());
    else host_present_expand_xrgb8888(src,w,h,pitch,rgba.data());
    host_present_stage_rgba(rgba.data(),w,h);
}
extern "C" void host_display_present_window(const uint32_t*p,int w,int h){
    host_present_first_write();
    host_present(p,w,h,32,nullptr,w*4);
    host_present_seal_window();
}
extern "C" int host_display_screen_size(int*w,int*h){
    if(!w||!h)return 0;
    *w=screen_w;*h=screen_h;return 1;
}
extern "C" void host_display_present_gpu2d(uint32_t id,int w,int h){
    host_gpu2d_present_readback(id,w,h);
}
int main(int argc,char**argv){
    if(argc!=2){fprintf(stderr,"Usage: pop_smoke <verified original executable>\n");return 2;}
    auto device=gpu::create_default_device();
    if(!device||strcmp(gpu::default_backend_name(),"metal")){
        fprintf(stderr,"smoke: no GPU device (actual Metal required)\n");return 3;
    }
    fprintf(stderr,"GPU backend: %s\n",gpu::default_backend_name());
    // Same production renderer and presenter used by the original smoke
    // host, but no game-specific scripts or entity memory inspection.
    auto*renderer=new D3DRenderer(device.get());
    if(!renderer->ok()){fprintf(stderr,"smoke: no renderer\n");return 3;}
    D3DRenderer::setShared(renderer);
    host_present_set_device(device.get());
    host_display_set_screen(screen_w,screen_h);
    host_present_start_offscreen(screen_w,screen_h);
    BootOptions opts;
    opts.exe=argv[1];opts.name="SSSS dedicated Metal";
    opts.activate=true;opts.load_mods=false;
    opts.tick=tick;opts.idle_wait=idle_wait;opts.report=report;
    opts.deadline_seconds=300.0;opts.deadline_grace=20.0;opts.close_unwind_grace=10.0;
    if(!boot_load(opts)){
        fprintf(stderr,"SSSS_DEDICATED_LOAD_FAILED %s\n",loader_error());
        host_present_stop();return 2;
    }
    offline_audio=host_audio_offline_begin(audio_rate,4096)!=0;
    if(!offline_audio){
        fprintf(stderr,"SSSS_DEDICATED_AUDIO_INIT_FAILED\n");
        host_present_stop();return 3;
    }
    fprintf(stderr,"SSSS_DEDICATED_METAL_HOST: original entry=%08x; no scripts, actual mixer, timed virtual-pad regression replay\n",loader_entry_point());
    fflush(stderr);
    boot_run();
    if(!sched_guest_threads_stopped()){
        fprintf(stderr,"SSSS_DEDICATED_WORKERS_OUTLIVED_SHUTDOWN\n");
        fflush(nullptr);std::_Exit(4);
    }
    host_audio_offline_end();
    host_present_stop();
    report(stdout,boot_abnormal_exit());
    // The outer probe requires intentional termination after verified frames.
    return boot_abnormal_exit()?3:0;
}
