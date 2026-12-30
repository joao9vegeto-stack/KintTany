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
    # Append new kinds after ALL pre-existing kinds, including CTAB.
    # Preserve existing numeric identities and keep the count truly last.
    begin=s.index("enum ComKind : uint16_t {")
    end=s.index("};",begin)
    enum=s[begin:end]
    if not enum.rstrip().endswith("K_SSSS_CTAB,"):
        raise RuntimeError("Unexpected final pre-existing COM kind")
    if "K_SSSS_COM_KIND_COUNT" in enum:raise RuntimeError("Duplicate COM sentinel")
    s=s[:end]+"    K_SSSS_XA_ENGINE,\n    K_SSSS_XA_VOICE,\n    K_SSSS_COM_KIND_COUNT,\n"+s[end:]
    end=s.index("};",begin)
    if not s[begin:end].rstrip().endswith("K_SSSS_COM_KIND_COUNT,"):
        raise RuntimeError("COM count is not final")
    p.write_text(s)
    # Extend every COM kind-dependent table together. Never shift a 64-bit
    # integer by a kind >=64 or skip a new object's destructor.
    p=k/"dx/com.cpp";s=p.read_text()
    s=rep(s,"#include <vector>","#include <vector>\n#include <bitset>")
    s=rep(s,"uint64_t g_kind_mask[IF_COUNT] = {0}; // bit per ComKind","constexpr size_t SSSS_COM_CAPACITY=static_cast<size_t>(K_SSSS_COM_KIND_COUNT);\nstd::bitset<SSSS_COM_CAPACITY> g_kind_mask[IF_COUNT]; // bit per ComKind")
    s=rep(s,"g_dtor[64]","g_dtor[SSSS_COM_CAPACITY]")
    s=rep(s,"g_ref_hook[64]","g_ref_hook[SSSS_COM_CAPACITY]")
    s=rep(s,"g_qi_hook[64]","g_qi_hook[SSSS_COM_CAPACITY]")
    s=rep(s,"g_view_filter[64]","g_view_filter[SSSS_COM_CAPACITY]")
    s=rep(s,"return (size_t)iface < IF_COUNT && (g_kind_mask[iface] & (uint64_t(1) << (unsigned)kind)) != 0;","return (size_t)iface < IF_COUNT && (size_t)kind < SSSS_COM_CAPACITY && g_kind_mask[iface].test((size_t)kind);")
    s=rep(s,"if (iface < IF_COUNT && (uint32_t)kind < 64)\n        g_kind_mask[iface] |= uint64_t(1) << (uint32_t)kind;","if ((size_t)iface < IF_COUNT && (size_t)kind < SSSS_COM_CAPACITY)\n        g_kind_mask[iface].set((size_t)kind);")
    s=rep(s,"if ((uint32_t)target->kind < 64 &&\n        !(g_kind_mask[want] & (uint64_t(1) << (uint32_t)target->kind))) {","if (!com_iface_binds(want,target->kind)) {")
    a="(size_t)o->kind < 64"
    if s.count(a)!=5:raise RuntimeError('COM capacity hook seam changed: '+a)
    s=s.replace(a,"(size_t)o->kind < SSSS_COM_CAPACITY")
    a="(size_t)kind < 64"
    if s.count(a)!=4:raise RuntimeError('COM capacity hook seam changed: '+a)
    s=s.replace(a,"(size_t)kind < SSSS_COM_CAPACITY")
    a="(size_t)target->kind < 64"
    if s.count(a)!=1:raise RuntimeError('COM capacity hook seam changed: '+a)
    s=s.replace(a,"(size_t)target->kind < SSSS_COM_CAPACITY")
    import re
    if re.search(r'g_(?:dtor|ref_hook|qi_hook|view_filter)\[64\]|g_kind_mask.*<<|(?:kind|->kind) < 64',s):
        raise RuntimeError("Legacy COM kind limit remains")
    p.write_text(s)
    # Existing graphics overlays still encode the original 64-bit bound.
    # Change the assertion, not the registration or implementation.
    p=k/"dx/d3d9.cpp";s=p.read_text()
    for kind,message in (("K_SSSS_CTAB","COM kind mask exhausted"),
                         ("K_D3D9SWAP","COM kind mask capacity"),
                         ("K_SSSS_STATEBLOCK","COM kind mask capacity")):
        a=f'static_assert({kind}<64,"{message}");'
        b=f'static_assert({kind}<K_SSSS_COM_KIND_COUNT,"{message}");'
        s=rep(s,a,b)
    if re.search(r'static_assert\s*\(\s*K_\w+\s*<\s*64\b',s):
        raise RuntimeError("Unmigrated graphics COM kind limit")
    p.write_text(s)
    print("SSSS_COM_REGISTRY_CAPACITY_READY: old graphics kinds preserved; final count includes CTAB and audio",flush=True)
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
