// Shared with xa_render only under xa_mu. Never hold the lock across Present.
static ssss_intro::Clock intro_clock;
static ssss_intro::Stretch intro_audio;
static uint32_t intro_voice;
static uint64_t intro_input, intro_output;
static void intro_tick(bool scene,uint64_t present_ns){
    const uint64_t now=os_monotonic_ns();
    static uint64_t samples[120],frames=0,present_total=0,last=0;
    static unsigned count=0;
    static bool was=false;
    static const bool enabled=std::getenv("RECOMP_SSSS_DISABLE_INTRO_SYNC")==nullptr;
    const uint64_t delta=last?now-last:0;
    last=now; ++frames;
    if(delta){samples[count++]=delta;present_total+=present_ns;}
    float ratio=1;uint64_t input=0,output=0,played=0,dry=0;
    const bool report=count>=120||scene!=was||(scene&&frames%30==0);
    {
        std::lock_guard<std::mutex> lock(xa_mu);
        intro_clock.tick(enabled&&scene,now);ratio=intro_clock.rate;
        if(scene&&!was){intro_input=intro_output=0;}
        if(report){
            input=intro_input;output=intro_output;
            for(const auto& entry:xa_voices){
                const auto& v=entry.second;
                if(!v.master&&v.connected&&v.channels==6){
                    played=uint64_t(v.samples);dry=v.underrun_frames;break;
                }
            }
        }
    }
    was=scene;
    if(report&&count){
        std::sort(samples,samples+count);
        fprintf(stderr,"SSSS_AV_WINDOW frame=%llu mono_ns=%llu frames=%u p50_ms=%.2f p95_ms=%.2f max_ms=%.2f present_ms=%.2f intro=%d tempo=%.4f stretch_in=%llu stretch_out=%llu source_samples=%llu dry=%llu\n",
            (unsigned long long)frames,(unsigned long long)now,count,samples[count/2]*1e-6,
            samples[(count-1)*95/100]*1e-6,samples[count-1]*1e-6,present_total*1e-6/count,
            int(scene),double(ratio),(unsigned long long)input,(unsigned long long)output,
            (unsigned long long)played,(unsigned long long)dry);
        count=0;present_total=0;
    }
}
