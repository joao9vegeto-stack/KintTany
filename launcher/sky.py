"""The launcher's moving sky: cosmos.metal under the pages, drawn by the GPU.
Apply after mobile_transition, whose landscape launch card this replaces."""
from pathlib import Path
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError(f"Sky seam changed ({s.count(a)}): "+a[:150])
    return s.replace(a,b,1)
def metal(k):
    m=k/"host/gpu/metal";src=(H/"cosmos.metal").read_text()
    if ')MSL"' in src:raise RuntimeError("Shader text would end its own literal")
    (m/"cosmos_msl.h").write_text('// Generated from launcher/cosmos.metal.\n#pragma once\nstatic const char kCosmosMsl[] = R"MSL('+src+')MSL";\n')
    p=m/"metal_device.mm";s=p.read_text()
    a='#include "shaders_msl.h"\n'
    s=rep(s,a,a+'#include "cosmos_msl.h"\n')
    for stage,hud in (("vertex","hud_v"),("fragment","hud_f")):
        a=f'    if (shader == "hud")\n        return "{hud}";\n'
        s=rep(s,a,f'    if (shader == "cosmos")\n        return "cosmos_{stage}";\n'+a)
    a='    if (shader == "hud")\n        return hud_lib_;\n'
    s=rep(s,a,a+'''    if (shader == "cosmos") { // only the launcher asks, so only it pays for compiling
        static id<MTLLibrary> lib = compile(device_, kCosmosMsl, "launcher sky");
        return lib;
    }
''')
    p.write_text(s)
def launcher(k):
    p=k/"host/launcher/launcher_sdl.cpp";s=p.read_text()
    s=rep(s,"#include <algorithm>\n","#include <algorithm>\n#include <cmath>\n")
    a="        format = device->swapchain_format(chain);\n"
    s=rep(s,a,a+"""#if defined(__APPLE__)
        gpu::RenderState state;
        state.color_format[0] = format;
        state.color_count = 1;
        sky = device->render_pipeline("cosmos", state);
#endif
""")
    a="    void show(const Canvas &c) {\n"
    s=rep(s,a,"""    gpu::Pipeline sky; // null: pages bring their own background
    gpu::Texture gas;  // the nebula, small
    int gas_w = 0, gas_h = 0;
    struct Look { // CosmosParams in cosmos.metal
        float screen[4] = {0, 0, 0, 0}, touch[4] = {.5f, .5f, 99, 0}, ui[4] = {1, 0, 1, 0}, sky[4] = {.5f, .4f, .19f, 0};
    };
    bool compose(Look look) {
        if (!sky || !chain || !texture)
            return false;
        gpu::Texture drawable = device->acquire(chain);
        if (!drawable)
            return false;
        const gpu::TextureDesc d = device->describe(drawable);
        look.screen[0] = float(d.width);
        look.screen[1] = float(d.height);
        if (d.width > d.height) {
            look.sky[0] = .74f;
            look.sky[1] = .5f;
            look.sky[2] = .36f;
        }
        const int gw = std::max(16, d.width / 6), gh = std::max(16, d.height / 6);
        if (!gas || gas_w != gw || gas_h != gh) {
            if (gas)
                device->destroy(gas);
            gas = device->create_texture({gw, gh, format, gpu::UsageSampled | gpu::UsageRenderTarget, 1});
            gas_w = gw;
            gas_h = gh;
        }
        gpu::CommandBuffer cb = device->begin();
        if (gas) {
            Look only = look;
            only.sky[3] = 1;
            gpu::RenderPass soft;
            soft.color_count = 1;
            soft.color[0].texture = gas;
            soft.color[0].load = gpu::Load::DontCare;
            soft.color[0].store = gpu::Store::Store;
            device->begin_render_pass(cb, soft);
            device->set_pipeline(cb, sky);
            device->set_bytes(cb, gpu::Stage::Fragment, 0, &only, sizeof only);
            device->set_texture(cb, gpu::Stage::Fragment, 0, texture);
            device->set_texture(cb, gpu::Stage::Fragment, 1, texture);
            device->draw(cb, gpu::Primitive::TriangleStrip, 0, 4);
            device->end_render_pass(cb);
        }
        gpu::RenderPass pass;
        pass.color_count = 1;
        pass.color[0].texture = drawable;
        pass.color[0].load = gpu::Load::DontCare;
        pass.color[0].store = gpu::Store::Store;
        device->begin_render_pass(cb, pass);
        device->set_pipeline(cb, sky);
        device->set_bytes(cb, gpu::Stage::Fragment, 0, &look, sizeof look);
        device->set_texture(cb, gpu::Stage::Fragment, 0, texture);
        device->set_texture(cb, gpu::Stage::Fragment, 1, gas ? gas : texture);
        device->draw(cb, gpu::Primitive::TriangleStrip, 0, 4);
        device->end_render_pass(cb);
        device->present(cb, chain, drawable, 0, nullptr);
        device->commit(cb);
        device->wait(cb);
        return true;
    }
"""+a)
    a="        gpu::Texture drawable = device->acquire(chain);\n        if (!drawable)\n            return;\n"
    s=rep(s,a,"        if (sky)\n            return; // compose() puts it on the screen\n"+a)
    a="        texture = {};\n        if (chain)\n"
    s=rep(s,a,"        texture = {};\n        if (gas)\n            device->destroy(gas);\n        gas = {};\n        if (chain)\n")
    a="    Canvas canvas;\n    std::vector<SDL_Gamepad *> pads;\n"
    s=rep(s,a,"""    launcher.set_layered(bool(presenter.sky));
    // Pages fade in over the sky; a page reads better when the sky steps back.
    Presenter::Look look;
    const uint64_t opened = SDL_GetTicksNS();
    uint64_t page_at = opened, touched = 0, active = opened, frame_at = 0;
    Screen page = launcher.screen();
    bool away = false;
    const auto seconds = [](uint64_t from) { return float(double(SDL_GetTicksNS() - from) / 1e9); };
    const auto touch = [&](float x, float y) {
        look.touch[0] = x;
        look.touch[1] = y;
        touched = SDL_GetTicksNS();
    };
    const auto compose = [&] {
        const float in = std::min(1.f, seconds(page_at) / .28f), ease = 1 - (1 - in) * (1 - in) * (1 - in);
        const float back = launcher.screen() == Screen::Main ? 0.f : 1.f;
        look.screen[2] = seconds(opened);
        look.screen[3] += (back - look.screen[3]) * .16f;
        look.touch[2] = touched ? seconds(touched) : 99;
        look.ui[0] = ease;
        look.ui[1] = (1 - ease) * .018f;
        presenter.compose(look);
    };
"""+a)
    a="        if (SDL_WaitEventTimeout(&e, busy ? 50 : 250)) {\n"
    s=rep(s,a,"""        int patience = busy ? 50 : 250;
        if (presenter.sky && !away) {
            // 60 a second while something answers the finger, 30 for the sky alone, and
            // 20 once nobody has touched it for a while: a launcher must not heat a phone.
            const uint64_t now = SDL_GetTicksNS();
            const float idle = seconds(active);
            const uint64_t step = (idle < 1.5f ? 16 : idle < 45 ? 33 : 50) * 1000000ull;
            patience = frame_at + step > now ? int((frame_at + step - now) / 1000000) : 0;
        }
        if (SDL_WaitEventTimeout(&e, patience)) {
"""); 
    a="                case SDL_EVENT_WINDOW_PIXEL_SIZE_CHANGED:\n"
    s=rep(s,a,"""                // Metal work from the background is refused, and would end the app.
                case SDL_EVENT_WILL_ENTER_BACKGROUND:
                case SDL_EVENT_DID_ENTER_BACKGROUND:
                    away = true;
                    break;
                case SDL_EVENT_DID_ENTER_FOREGROUND:
                    away = false;
                    redraw = true;
                    break;
"""+a)
    a="            do {\n                switch (e.type) {\n"
    s=rep(s,a,"""            do {
                if (e.type >= SDL_EVENT_KEY_DOWN && e.type < SDL_EVENT_CLIPBOARD_UPDATE)
                    active = SDL_GetTicksNS();
                switch (e.type) {
""")
    a="                        to_canvas(e.button.x, e.button.y, &x, &y);\n"
    s=rep(s,a,a+"                        if (e.type == SDL_EVENT_MOUSE_BUTTON_DOWN && dw > 0 && dh > 0)\n                            touch(float(x) / float(dw), float(y) / float(dh));\n")
    a="                case SDL_EVENT_FINGER_DOWN:\n                case SDL_EVENT_FINGER_UP:\n"
    s=rep(s,a,a+"                    if (e.type == SDL_EVENT_FINGER_DOWN)\n                        touch(e.tfinger.x, e.tfinger.y);\n")
    a="        SDL_GetWindowSizeInPixels(window, &dw, &dh);\n        SDL_GetWindowSize(window, &bw, &bh);\n        if (dw <= 0 || dh <= 0)\n            continue;\n"
    s=rep(s,a,"        if (away || (SDL_GetWindowFlags(window) & SDL_WINDOW_MINIMIZED))\n            continue;\n"+a+"""        if (SDL_Rect safe; SDL_GetWindowSafeArea(window, &safe) && bw > 0 && bh > 0) {
            const float kx = float(dw) / float(bw), ky = float(dh) / float(bh);
            launcher.set_safe({float(safe.x) * kx, float(safe.y) * ky, float(std::max(0, bw - safe.x - safe.w)) * kx,
                               float(std::max(0, bh - safe.y - safe.h)) * ky});
        }
        if (launcher.screen() != page) {
            page = launcher.screen();
            page_at = SDL_GetTicksNS();
        }
""")
    a="            if (!options.dump_path.empty())\n                write_ppm(options.dump_path, canvas, bgra);\n        }\n    }\n"
    s=rep(s,a,a[:-6]+"""        if (presenter.sky) {
            frame_at = SDL_GetTicksNS();
            compose();
        }
    }
    // Leaving: into light for the game, into the dark for the home screen.
    if (presenter.sky && canvas.width() > 0 && !away) {
        const bool play = launcher.finished() && !launcher.quit();
        const uint64_t from = SDL_GetTicksNS();
        for (float t = 0; t < 1;) {
            t = std::min(1.f, seconds(from) / (play ? .5f : .3f));
            look.screen[2] = seconds(opened);
            look.touch[2] = touched ? seconds(touched) : 99;
            look.touch[3] = play ? t : 0;
            look.ui[0] = 1 - t;
            look.ui[2] = play ? 1 : 1 - t;
            presenter.compose(look);
            SDL_Delay(8);
        }
    }
""")
    a=s.index('            const std::string msg="INICIANDO JOGO..."');b=s.index("            presenter.show(canvas);\n",a)
    s=s[:a]+"            cosmos_launch_card(canvas, bool(presenter.sky));\n"+s[b:]
    s=rep(s,"""            presenter.show(canvas);
            fprintf(stderr,"SSSS_LAUNCH_CARD landscape=%dx%d text=%d scale=%d\\n",pw,ph,tw,scale);""","""            presenter.show(canvas);
            if (presenter.sky) { // the light of the launch settles into the sky it opened
                look.ui[3] = 1; // the emblem, whatever the sky was doing
                const uint64_t from = SDL_GetTicksNS();
                for (float t = 0; t < 1;) {
                    t = std::min(1.f, seconds(from) / .45f);
                    look.screen[2] = seconds(opened);
                    look.screen[3] = .25f;
                    look.touch[2] = 99;
                    look.touch[3] = (1 - t) * .9f;
                    look.ui[0] = t;
                    look.ui[1] = 0;
                    look.ui[2] = 1;
                    presenter.compose(look);
                    SDL_Delay(8);
                }
            }
            fprintf(stderr, "SSSS_LAUNCH_CARD landscape=%dx%d sky=%d\\n", pw, ph, int(bool(presenter.sky)));""")
    p.write_text(s)
def kit(k):
    metal(k);launcher(k)
    print("SSSS_LAUNCHER_SKY_READY",flush=True)
