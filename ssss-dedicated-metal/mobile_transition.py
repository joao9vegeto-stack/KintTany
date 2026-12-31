"""Separate the launcher portrait phase from the native landscape game."""
from pathlib import Path
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Mobile transition seam changed: "+a[:120])
    return s.replace(a,b,1)
def apply(k):
    # Both orientations are allowed in the bundle; the SDL/UIKit mask is
    # portrait until explicit Play, then landscape only.
    p=k/"host/Info-ios.plist.in";s=p.read_text()
    a='<key>UISupportedInterfaceOrientations~ipad</key>\n    <array><string>UIInterfaceOrientationLandscapeLeft</string>'
    s=rep(s,a,'<key>UISupportedInterfaceOrientations~ipad</key>\n    <array><string>UIInterfaceOrientationPortrait</string><string>UIInterfaceOrientationLandscapeLeft</string>')
    import plistlib
    doc=plistlib.loads(s.encode())
    allowed={"UIInterfaceOrientationPortrait","UIInterfaceOrientationLandscapeLeft","UIInterfaceOrientationLandscapeRight"}
    assert all(set(doc[key])==allowed for key in ("UISupportedInterfaceOrientations","UISupportedInterfaceOrientations~ipad"))
    p.write_text(s)
    p=k/"host/sdl/platform_ui_ios.mm";s=p.read_text()
    a='''    SDL_SetHint(SDL_HINT_ORIENTATIONS,
                UIDevice.currentDevice.userInterfaceIdiom == UIUserInterfaceIdiomPad
                    ? "LandscapeLeft LandscapeRight"
                    : "LandscapeLeft LandscapeRight Portrait");'''
    s=rep(s,a,'    SDL_SetHintWithPriority(SDL_HINT_ORIENTATIONS,"Portrait",SDL_HINT_OVERRIDE);')
    a='    recomp_env_apply_file((documents_dir() + "/switches.txt").c_str());'
    s=rep(s,a,a+r'''
    // Visible, container-specific save directory. Do not use HOME for the
    // Documents root under LiveContainer. Never create fake save data.
    const std::string docs=documents_dir();
    if(!docs.empty()){
        const std::string root=docs+"/saves";
        std::error_code ec;
        fs::create_directories(root,ec);
        if(!ec&&fs::is_directory(root,ec)&&!ec&&::setenv("SSSS_LOCAL_SAVE_ROOT",root.c_str(),1)==0)
            fprintf(stderr,"SSSS_VISIBLE_SAVE_ROOT %s\n",root.c_str());
        else fprintf(stderr,"SSSS_VISIBLE_SAVE_ROOT_FAILED %s\n",ec.message().c_str());
    }
''')
    s=rep(s,'#include <algorithm>','#include <algorithm>\n#include <cstdlib>')
    a='''    SDL_Window *w = SDL_CreateWindow(
        title, 0, 0, surface_flag | SDL_WINDOW_FULLSCREEN | SDL_WINDOW_HIGH_PIXEL_DENSITY);'''
    s=rep(s,a,'''    SDL_Window *w = SDL_CreateWindow(
        title, 540, 960, surface_flag | SDL_WINDOW_FULLSCREEN | SDL_WINDOW_HIGH_PIXEL_DENSITY);''')
    a='bool platform_ui_handle_lifecycle(const SDL_Event &e) {'
    impl=r'''
// A real UIKit control outside the guest input surface. Use the existing
// SDL quit -> guest WM_CLOSE -> normal save/teardown path, never exit(0).
static void ssss_ios_exit_button(SDL_Window *w,bool playing){
    UIWindow *window=(__bridge UIWindow *)SDL_GetPointerProperty(
        SDL_GetWindowProperties(w),SDL_PROP_WINDOW_UIKIT_WINDOW_POINTER,nullptr);
    UIView *view=window.rootViewController.view;
    if(!view)return;
    constexpr NSInteger tag=0x53535351;
    UIView *old=[view viewWithTag:tag];
    if(!playing){[old removeFromSuperview];return;}
    if(old){[view bringSubviewToFront:old];return;}
    UIButton *button=[UIButton buttonWithType:UIButtonTypeSystem];
    button.tag=tag;
    button.translatesAutoresizingMaskIntoConstraints=NO;
    [button setTitle:@"Sair" forState:UIControlStateNormal];
    [button setTitleColor:UIColor.whiteColor forState:UIControlStateNormal];
    button.titleLabel.font=[UIFont boldSystemFontOfSize:13];
    button.backgroundColor=[UIColor colorWithWhite:0 alpha:0.70];
    button.layer.cornerRadius=8;
    button.accessibilityLabel=@"Sair do jogo";
    [button addAction:[UIAction actionWithHandler:^(__kindof UIAction *action){
        (void)action;
        UIViewController *vc=top_controller(w);
        if(!vc||[vc isKindOfClass:UIAlertController.class])return;
        UIAlertController *alert=[UIAlertController alertControllerWithTitle:@"Sair do jogo?"
            message:@"O progresso não salvo pode ser perdido."
            preferredStyle:UIAlertControllerStyleAlert];
        [alert addAction:[UIAlertAction actionWithTitle:@"Cancelar" style:UIAlertActionStyleCancel handler:nil]];
        [alert addAction:[UIAlertAction actionWithTitle:@"Sair" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *choice){
            (void)choice;
            SDL_Event ev{};ev.type=SDL_EVENT_QUIT;
            if(SDL_PushEvent(&ev))fprintf(stderr,"SSSS_EXIT_REQUESTED graceful SDL quit\n");
            else fprintf(stderr,"SSSS_EXIT_REQUEST_FAILED %s\n",SDL_GetError());
        }]];
        [vc presentViewController:alert animated:YES completion:nil];
    }] forControlEvents:UIControlEventTouchUpInside];
    [view addSubview:button];
    [NSLayoutConstraint activateConstraints:@[
        [button.centerXAnchor constraintEqualToAnchor:view.safeAreaLayoutGuide.centerXAnchor constant:-82],
        [button.topAnchor constraintEqualToAnchor:view.safeAreaLayoutGuide.topAnchor constant:8],
        [button.widthAnchor constraintEqualToConstant:56],
        [button.heightAnchor constraintEqualToConstant:28]
    ]];
    fprintf(stderr,"SSSS_EXIT_BUTTON_READY\n");
}

// Only the window owned by this SDL host, on the UI thread. Do not alter
// other apps' scenes or use private rotation APIs.
void ssss_ios_orientation(SDL_Window *w, bool playing) {
    if(!w)return;
    ssss_ios_exit_button(w,playing);
    const char *phase=playing?"game":"launcher";
    int current_w=0,current_h=0;SDL_GetWindowSize(w,&current_w,&current_h);
    const char *old_hint=SDL_GetHint(SDL_HINT_ORIENTATIONS);
    if(playing&&current_w>current_h&&old_hint&&SDL_strcmp(old_hint,"LandscapeLeft LandscapeRight")==0)return;
    SDL_SetHintWithPriority(SDL_HINT_ORIENTATIONS,
        playing?"LandscapeLeft LandscapeRight":"Portrait",SDL_HINT_OVERRIDE);
    UIWindow *uiwindow=(__bridge UIWindow *)SDL_GetPointerProperty(
        SDL_GetWindowProperties(w),SDL_PROP_WINDOW_UIKIT_WINDOW_POINTER,nullptr);
    if(!uiwindow){fprintf(stderr,"SSSS_ORIENTATION_NO_WINDOW phase=%s\n",phase);return;}
    [uiwindow.rootViewController setNeedsUpdateOfSupportedInterfaceOrientations];
    UIWindowScene *scene=uiwindow.windowScene;
    if(!scene){fprintf(stderr,"SSSS_ORIENTATION_NO_SCENE phase=%s\n",phase);return;}
    UIInterfaceOrientationMask mask=playing?UIInterfaceOrientationMaskLandscape:UIInterfaceOrientationMaskPortrait;
    UIWindowSceneGeometryPreferencesIOS *prefs=
        [[UIWindowSceneGeometryPreferencesIOS alloc] initWithInterfaceOrientations:mask];
    [scene requestGeometryUpdateWithPreferences:prefs errorHandler:^(NSError *error){
        fprintf(stderr,"SSSS_ORIENTATION_REQUEST_FAILED phase=%s error=%s\n",phase,error.localizedDescription.UTF8String);
    }];
    fprintf(stderr,"SSSS_ORIENTATION_REQUEST phase=%s\n",phase);
    // The game can safely start with the current drawable and resize on SDL's
    // event; only a short, bounded pump permits the asynchronous rotation to
    // settle. Do not wait for the user or force a fixed launch delay.
    if(playing){
        const uint64_t end=SDL_GetTicksNS()+500000000ull;
        do {
            SDL_PumpEvents();
            int width=0,height=0;
            if(SDL_GetWindowSize(w,&width,&height)&&width>height){
                fprintf(stderr,"SSSS_ORIENTATION_GAME_READY %dx%d\n",width,height);
                return;
            }
            SDL_Delay(5);
        }while(SDL_GetTicksNS()<end);
        fprintf(stderr,"SSSS_ORIENTATION_GAME_PENDING: normal SDL resize remains enabled\n");
    }
}
'''
    p.write_text(rep(s,a,impl+"\n"+a))
    p=k/"host/sdl/platform_ui.h";s=p.read_text()
    a='bool platform_ui_handle_lifecycle(const SDL_Event &e);'
    p.write_text(rep(s,a,a+'\n#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\nvoid ssss_ios_orientation(SDL_Window *, bool playing);\n#endif'))
    p=k/"host/launcher/launcher_sdl.cpp";s=p.read_text()
    s=rep(s,'#include "../gpu/gpu.h"','#include "../gpu/gpu.h"\n#include "../sdl/platform_ui.h"')
    a='    SDL_RaiseWindow(window);'
    s=rep(s,a,a+'\n#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\n    ssss_ios_orientation(window,false);\n#endif')
    a='    for (SDL_Gamepad *g : pads)\n        SDL_CloseGamepad(g);\n    presenter.close();'
    # Show one honest launch acknowledgement before releasing the launcher
    # swapchain. It does not claim percentage or hold the process artificially.
    s=rep(s,a,r'''#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    if(launcher.finished()&&!launcher.quit()&&canvas.width()>0&&canvas.height()>0){
        // Draw after the phase change using the actual landscape pixel size,
        // not a portrait canvas stretched by the drawable during rotation.
        ssss_ios_orientation(window,true);
        int pw=0,ph=0;
        SDL_GetWindowSizeInPixels(window,&pw,&ph);
        if(pw>ph&&ph>0){
            presenter.resize(pw,ph);
            canvas.resize(pw,ph,presenter.format==gpu::Format::BGRA8);
            const std::string msg="INICIANDO JOGO...";
            int scale=std::max(1,ph/150);
            while(scale>1&&Canvas::text_width(msg,scale)>pw*3/5)--scale;
            const int tw=Canvas::text_width(msg,scale),th=7*scale;
            canvas.fill({0,0,pw,ph},{8,12,27,255});
            canvas.text(std::max(0,(pw-tw)/2),std::max(0,(ph-th)/2),
                        msg,scale,{242,199,114,255});
            presenter.show(canvas);
            fprintf(stderr,"SSSS_LAUNCH_CARD landscape=%dx%d text=%d scale=%d\n",pw,ph,tw,scale);
        }
    }
#endif
'''+a)
    p.write_text(s)
    p=k/"host/sdl/main.cpp";s=p.read_text()
    a='int main(int argc, char **argv) {'
    s=rep(s,a,'#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)\nextern "C" { uint64_t ssss_play_started_ns=0; }\n#endif\n'+a)
    a='    std::string exe = game.exe;'
    s=rep(s,a,a+r'''
    const uint64_t ssss_launch_ns=SDL_GetTicksNS();
#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    ssss_play_started_ns=os_monotonic_ns();
    // The launcher has already returned a valid chosen game. Its swapchain
    // is closed; request landscape before the game presenter is created.
    ssss_ios_orientation(g_window,true);
    note_screen_size();
#endif
''')
    a="    // The music's synth, built here and not later."
    s=rep(s,a,r'''    if (platform_ui_touch_device() && !mods_controls_initialized()) {
        mods_controls_init(RECOMP_CONTROLS_DEFAULT_LAYOUT);
        fprintf(stderr,"SSSS_LOCAL_TOUCH_HUD_READY: layout=%s\n",mods_controls_layout_name().c_str());
        fflush(stderr);
    }
    fprintf(stderr,"SSSS_STARTUP_HOST_READY_MS %llu\n",(unsigned long long)((SDL_GetTicksNS()-ssss_launch_ns)/1000000ull));
'''+a)
    p.write_text(s)
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    a='    ++presents;'
    s=rep(s,a,a+r'''
#if defined(__APPLE__) && defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    if(presents==1){
        extern uint64_t ssss_ios_play_start_clock();
        const uint64_t started=ssss_ios_play_start_clock();
        if(started)fprintf(stderr,"SSSS_PLAY_TO_FIRST_PRESENT_MS %llu\n",
                          (unsigned long long)((os_monotonic_ns()-started)/1000000ull));
    }
#endif
''')
    # Use the C++ getter defined in the iOS main TU, so the GPU file does
    # not require an extern-C declaration in block scope.
    p.write_text(s)
    p=k/"host/sdl/main.cpp";s=p.read_text()
    a='extern "C" { uint64_t ssss_play_started_ns=0; }'
    p.write_text(rep(s,a,a+'\nuint64_t ssss_ios_play_start_clock(){return ssss_play_started_ns;}'))
    print("SSSS_MOBILE_TRANSITION_READY: portrait launcher, explicit Play then landscape; first present timing",flush=True)
