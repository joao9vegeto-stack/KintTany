"""Launcher Settings that used to do nothing: 30 (half the drawing, full game
speed), 120 (generated pictures between the game's own) and HDR."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Frame output seam changed ({s.count(a)}): "+a[:150])
    return s.replace(a,b,1)
def kit(k):
    m=k/"host/gpu/metal"
    for n in ("frame_output.h","frame_output.mm","frame-output-clock.h"):shutil.copyfile(H/n,m/n)
    src=(H/"frame-output.metal").read_text()
    if ')MSL"' in src:raise RuntimeError("Shader text would end its own literal")
    (m/"frame_output_msl.h").write_text("// Generated from ssss-dedicated-metal/frame-output.metal.\n#pragma once\n"
        "static const char kFrameOutputMsl[] =\n"+"\n".join('R"MSL('+"".join(part)+')MSL"' for part in chunks(src))+";\n")
    # Every list that compiles the Metal device compiles this beside it.
    found=0
    for p in (k/"host/gpu/CMakeLists.txt",k/"host/CMakeLists.txt",k/"CMakeLists.txt"):
        s=p.read_text();n=s.count("metal/metal_surface.mm")
        if n:
            import re
            s=re.sub(r"(\S*)metal/metal_surface\.mm",lambda x:x.group(0)+" "+x.group(1)+"metal/frame_output.mm",s)
            p.write_text(s);found+=n
    if not found:raise RuntimeError("Metal source list not found")
    p=m/"metal_device.h";s=p.read_text()
    s=rep(s,'#include "../gpu.h"\n','#include "../gpu.h"\n#include "frame_output.h"\n')
    s=rep(s,"        int w = 0, h = 0;\n        std::unordered_map<uint64_t, id<CAMetalDrawable>> drawables; // by texture id\n",
            "        int w = 0, h = 0;\n        std::unordered_map<uint64_t, id<CAMetalDrawable>> drawables; // by texture id\n"
            "        std::shared_ptr<FrameOutput> output; // HDR or generated frames\n")
    p.write_text(s)
    p=m/"metal_device.mm";s=p.read_text()
    a="""    chain.layer = layer;
    chain.w = width;
    chain.h = height;
"""
    s=rep(s,a,a+"    chain.output = FrameOutput::create(device_, queue_, layer, width, height);\n")
    a="""        layer = it->second.layer;
    }
    layer.drawableSize = CGSizeMake(width, height);"""
    s=rep(s,a,"        if (it->second.output)\n            it->second.output->resize(width, height);\n"+a)
    a="""        CAMetalLayer *layer;
        {
            std::lock_guard lock(mutex_);
            auto it = swapchains_.find(s.id);
            if (it == swapchains_.end())
                return {};
            layer = it->second.layer;
        }
"""
    s=rep(s,a,"""        CAMetalLayer *layer;
        std::shared_ptr<FrameOutput> output;
        {
            std::lock_guard lock(mutex_);
            auto it = swapchains_.find(s.id);
            if (it == swapchains_.end())
                return {};
            layer = it->second.layer;
            output = it->second.output;
        }
        if (output) // a picture of ours; present() takes it to the display
            return import_texture(output->acquire());
""")
    a="""    std::lock_guard lock(mutex_);
    auto it = swapchains_.find(s.id);
    if (it != swapchains_.end())
        it->second.drawables.erase(t.id);
    textures_.erase(t.id);
"""
    s=rep(s,a,"""    std::lock_guard lock(mutex_);
    auto it = swapchains_.find(s.id);
    if (it != swapchains_.end()) {
        it->second.drawables.erase(t.id);
        auto tex = textures_.find(t.id);
        if (it->second.output && tex != textures_.end())
            it->second.output->release(tex->second.texture);
    }
    textures_.erase(t.id);
""")
    a="            auto d = chain->second.drawables.find(t.id);\n"
    s=rep(s,a,"""            if (chain->second.output) {
                output = chain->second.output;
                auto tex = textures_.find(t.id);
                if (tex == textures_.end())
                    return;
                picture = tex->second.texture;
                textures_.erase(tex);
                end_encoders(*c);
                buffer = c->buffer;
            }
            if (!output) {
"""+a)
    a="""            buffer = c->buffer;
        }
        if (presented) {"""
    s=rep(s,a,"""            buffer = c->buffer;
            }
        }
        if (output) {
            output->present(buffer, picture, std::move(presented));
            return;
        }
        if (presented) {""")
    a="        id<CAMetalDrawable> drawable;\n        id<MTLCommandBuffer> buffer;\n"
    s=rep(s,a,a+"        std::shared_ptr<FrameOutput> output;\n        id<MTLTexture> picture;\n")
    # The output joins its display thread: not under the device's lock.
    a="""void MetalDevice::destroy(Swapchain s) {
    std::lock_guard lock(mutex_);
"""
    s=rep(s,a,"""void MetalDevice::destroy(Swapchain s) {
    std::shared_ptr<FrameOutput> output; // outlives the lock below
    std::lock_guard lock(mutex_);
""")
    a="    for (auto &[tex_id, drawable] : it->second.drawables)\n"
    s=rep(s,a,"    output = std::move(it->second.output);\n"+a)
    p.write_text(s)
    # The presenter: nothing to repeat while the output keeps the display fed,
    # the counter shows what the display got, and frames that were not drawn.
    p=k/"host/present_thread.cpp";s=p.read_text()
    a='extern "C" __attribute__((weak)) void host_present_mode('
    s=rep(s,a,"""// The Metal output defines these (gpu/metal/frame_output.mm).
extern "C" __attribute__((weak)) double host_output_fps(void) {
    return 0;
}
extern "C" __attribute__((weak)) int host_output_generating(void) {
    return 0;
}
"""+a)
    a="                if (!last_id)\n                    return;\n"
    s=rep(s,a,a+"                if (host_output_generating())\n                    return;\n")
    a="                    snapshot = pacing.snapshot(ts, drops);\n"
    s=rep(s,a,a+"                    if (const double shown = host_output_fps(); shown > 0)\n                        snapshot.display_fps = shown;\n")
    a='extern "C" void host_frame_seal() {'
    s=rep(s,a,"""// This frame was not drawn (SSSS_HALF_RATE): the display keeps the one it has.
extern "C" void host_present_undrawn(void) {
    auto s = active.load();
    if (!s)
        return;
    std::lock_guard lock(s->mutex);
    if (s->writing)
        s->writing->dropped = true;
}
"""+a)
    p.write_text(s)
    # 30: the game runs all its 60 steps a second; of every second one, what
    # goes to a screen-sized picture is neither queued nor drawn nor shown.
    # Smaller targets (shadows, baked textures) are always drawn.
    p=k/"dx/d3d9.cpp";s=p.read_text()
    a="static void gpu_draw_fixed(ComObj *dev, HostD9Draw &d) {"
    s=rep(s,a,"""namespace ssss_thirty {
// Asked at the first draw: the launcher's choice is not known before main().
static bool on() {
    static const bool v = [] { const char *e = recomp_env("SSSS_HALF_RATE"); return e && *e == '1'; }();
    return v;
}
static bool off_turn = false;
static bool skips(ComObj *dev) {
    if (!off_turn)
        return false;
    ComObj *bb = device_backbuffer(dev), *t = com_get(dev->render_target);
    return !t || (bb && t->width == bb->width && t->height == bb->height);
}
static bool turn() { // at Present: was this frame left out?
    const bool was = off_turn;
    off_turn = on() && !off_turn;
    return was;
}
} // namespace ssss_thirty
"""+a)
    if s.count("    host_d9_draw(&d);\n")!=2:raise RuntimeError("Draw hand-over changed")
    s=s.replace("    host_d9_draw(&d);\n","    if (!ssss_thirty::skips(dev))\n        host_d9_draw(&d);\n")
    a="""void Dev_Clear(X86 *c) {"""
    s=rep(s,a,'// The presenter defines it.\nextern "C" __attribute__((weak)) void host_present_undrawn(void) {}\nnamespace ssss_thirty { static bool skips(ComObj *dev); static bool turn(); }\n'+a)
    a="    if (gpu_on()) {\n        HostD9Target target = gpu_target(dev);\n"
    s=rep(s,a,"    if (gpu_on() && ssss_thirty::skips(dev)) {\n        com_ret(c, D3D_OK9);\n        return;\n    }\n"+a)
    a="        host_d9_present(bb->id, bb->width, bb->height);\n"
    s=rep(s,a,"        if (ssss_thirty::turn())\n            host_present_undrawn();\n        else\n    "+a)
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="int main() {\n    mem_init();\n"
    s=rep(s,a,r'''// 30 pictures a second: every second frame leaves out what goes to the screen and
// to pictures of its size; smaller targets are always drawn.
static void ssss_half_test(){
    const uint32_t dev=device(),out=sc(0x700);
    CHECK(call_method(dev,89,{0x44})==0);
    const float tri[3][5]={{0,0,0.5f,1,0},{8,0,0.5f,1,0},{0,8,0.5f,1,0}};
    std::memcpy(gm_ptr(sc(0x600)),tri,sizeof tri);
    CHECK(call_method(dev,23,{4,4,1,1,21,0,out,0})==0);const uint32_t small=rd32(out);
    CHECK(call_method(small,18,{0,out})==0);const uint32_t level=rd32(out);
    CHECK(call_method(dev,18,{0,0,0,out})==0);const uint32_t back=rd32(out);
    gpu_capture=true;
    for(unsigned frame=0;frame<6;++frame){
        uint32_t before=gpu_draws;
        CHECK(call_method(dev,37,{0,level})==0);
        CHECK(call_method(dev,83,{4,1,sc(0x600),20})==0);
        CHECK(gpu_draws==before+1);
        CHECK(call_method(dev,37,{0,back})==0);
        before=gpu_draws;
        CHECK(call_method(dev,83,{4,1,sc(0x600),20})==0);
        CHECK(gpu_draws==before+(frame&1?0u:1u));
        CHECK(call_method(dev,17,{0,0,0,0})==0);
    }
    gpu_capture=false;
}
'''+a)
    a='    if(std::getenv("SSSS_BOOL_ONLY")){\n'
    s=rep(s,a,'''    if(std::getenv("RECOMP_SSSS_HALF_RATE")){
        ssss_half_test();
        std::printf("SSSS_HALF_RATE_TEST %d %d\\n",g_checks,g_failures);
        std::fflush(stdout);std::fflush(stderr);
        std::_Exit(g_failures?1:0);
    }
'''+a)
    p.write_text(s)
    # Settings. The fifth number tells a file written since the options work:
    # an older one says 30 FPS only because that was the untouched default.
    p=k/"host/sdl/main.cpp";s=p.read_text()
    a="    if(!(settings>>mode>>fps>>hdr>>hud)){mode=2;fps=0;hdr=0;hud=1;}\n"
    s=rep(s,a,"""    int format=0;
    if(!(settings>>mode>>fps>>hdr>>hud)){mode=2;fps=1;hdr=0;hud=1;}
    else if(!(settings>>format)||format<2){fps=1;hdr=0;}
    fps=std::clamp(fps,0,2);
    if(fps==0)os_setenv("RECOMP_SSSS_HALF_RATE","1");
    if(fps==2)os_setenv("RECOMP_SSSS_FRAMEGEN","1");
    if(hdr)os_setenv("RECOMP_SSSS_HDR","1");
""")
    p.write_text(s)
    # Without this key an iPhone display never leaves 60 Hz for an app.
    p=k/"host/Info-ios.plist.in";s=p.read_text()
    a="    <key>LSSupportsGameMode</key><true/>\n"
    s=rep(s,a,a+"    <key>CADisableMinimumFrameDurationOnPhone</key><true/>\n");p.write_text(s)
    print("SSSS_FRAME_OUTPUT_READY half rate, generated frames, HDR",flush=True)
def chunks(src,size=12000):
    part=[];n=0
    for line in src.splitlines(keepends=True):
        if n+len(line)>size and part:yield part;part=[];n=0
        part.append(line);n+=len(line)
    yield part
