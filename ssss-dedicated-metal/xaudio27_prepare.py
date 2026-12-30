"""Native PCM XAudio2.7 bridge, sharing the existing host stereo mixer."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("XAudio seam changed: "+a[:100])
    return s.replace(a,b,1)
def apply(k,root):
    p=k/"dx/com.h";s=p.read_text()
    s=rep(s,"    IF_D3DSTATEBLOCK9,","    IF_D3DSTATEBLOCK9,\n    IF_SSSS_XA_ENGINE,\n    IF_SSSS_XA_MASTER,\n    IF_SSSS_XA_SOURCE,")
    s=rep(s,"    K_SSSS_STATEBLOCK,","    K_SSSS_STATEBLOCK,\n    K_SSSS_XA_ENGINE,\n    K_SSSS_XA_VOICE,")
    p.write_text(s)
    p=k/"dx/host_api.h";s=p.read_text()
    a="void host_audio_play(const HostAudioPlay *p);"
    p.write_text(rep(s,a,a+"\ntypedef void (*HostXAudioRender)(float*,float*,uint32_t,double);\nint host_audio_set_xaudio_source(HostXAudioRender render);"))
    p=k/"dx/host_api.cpp";s=p.read_text()
    a="HOST_DEFAULT void host_audio_play(const HostAudioPlay *) {}"
    p.write_text(rep(s,a,a+"\nHOST_DEFAULT int host_audio_set_xaudio_source(HostXAudioRender) {return 0;}"))
    p=k/"host/audio/mixer.cpp";s=p.read_text()
    a="HostAudioMusicRender g_music = nullptr;"
    s=rep(s,a,a+"\nHostXAudioRender g_xaudio = nullptr;")
    a="        if (g_music)\n            g_music(g_music_context, left, right, frames);"
    s=rep(s,a,a+"\n        if (g_xaudio)g_xaudio(left,right,frames,g_render_rate);")
    a='extern "C" void host_audio_set_music_source(HostAudioMusicRender render, void *context) {'
    s=rep(s,a,'''extern "C" int host_audio_set_xaudio_source(HostXAudioRender render) {
    if(render && !host_audio_engine())return 0;
    if(render)host_audio_engine_run();
    std::lock_guard<std::mutex> lock(g_render_mutex);
    g_xaudio=render;return 1;
}
'''+a)
    p.write_text(s)
    shutil.copyfile(H/"xaudio27.inc",k/"dx/ssss_xaudio27.inc")
    p=k/"dx/dx.cpp";s=p.read_text()
    s=rep(s,'#include "../runtime/imports.h"','#include "../runtime/imports.h"\n#include "ssss_xaudio27.inc"')
    s=rep(s,"    dsound_register();","    dsound_register();\n    ssss_xa_register();")
    s=rep(s,"    mf_frame_pump(c);","    mf_frame_pump(c);\n    ssss_xa_pump(c);")
    s=rep(s,"void dx_reset() {","void dx_reset() {\n    ssss_xa_reset();")
    p.write_text(s)
    p=root/"ssss-host/audit.cpp";s=p.read_text()
    a="    CHECK(!imports_resolve(\"steam_api.dll\",\"__SSSS_UNKNOWN_TEST_EXPORT\"));"
    s=rep(s,a,'''    {
        extern bool ssss_xaudio_selftest();
        CHECK(ssss_xaudio_selftest());
        uint32_t p=heap_alloc(48,true);CHECK(p);
        if(p){
            const unsigned char cls[]={0x85,0x86,0x50,0x5a,0x54,0xa2,0xba,0x4f,0x9b,0x82,0x9a,0x24,0xb0,0x03,0x06,0xaf};
            const unsigned char iid[]={0x58,0x1f,0xcf,0x8b,0xe7,0x9f,0x83,0x45,0x8a,0xc6,0xe2,0xad,0xc4,0x65,0xc8,0xbb};
            memcpy(gm_ptr(p),cls,16);memcpy(gm_ptr(p+16),iid,16);
            CHECK(invoke(c,"ole32.dll","CoCreateInstance",{p,0,1,p+16,p+32},5)==0);
            uint32_t obj=rd32(p+32);CHECK(obj&&gm_valid(obj,4));
            if(obj){CHECK(invoke(c,"xaudio2_7.dll","IXAudio2::GetDeviceCount",{obj,p+36},2)==0);CHECK(rd32(p+36)==0);
                CHECK(invoke(c,"xaudio2_7.dll","IXAudio2::Release",{obj},1)==0);}
            heap_free(p);
        }
        fprintf(stderr,"SSSS_XAUDIO27_ABI_TESTED\\n");
    }
'''+a)
    # Python string escape: generated C++ diagnostic needs a literal backslash.
    s=s.replace('fprintf(stderr,"SSSS_XAUDIO27_ABI_TESTED\n");','fprintf(stderr,"SSSS_XAUDIO27_ABI_TESTED\\n");')
    p.write_text(s)
    print("SSSS_XAUDIO27_PCM_CONTRACT_READY",flush=True)
