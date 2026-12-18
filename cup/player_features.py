"""Cuphead-only UI/host changes. Apply after deferred launcher patch and cache merge."""
import json,subprocess,sys,tempfile
from contextlib import contextmanager
from pathlib import Path
EDITS=json.loads("{\"dm/ios/Sources/GameMenu.swift\":[[\"    items.insert(UIMenu(options: .displayInline, children: [shot]), at: 0)\\n    return items\",\"    items.insert(UIMenu(options: .displayInline, children: [shot]), at: 0)\\n    let quit = UIAction(title: \\\"Confirmar saída\\\", image: UIImage(systemName: \\\"power\\\"), attributes: .destructive) { _ in\\n        front_cup_quit()\\n    }\\n    let exitMenu = UIMenu(title: \\\"Sair do jogo\\\", subtitle: \\\"O progresso ainda não salvo poderá ser perdido.\\\", image: UIImage(systemName: \\\"rectangle.portrait.and.arrow.right\\\"), children: [quit])\\n    items.append(UIMenu(options: .displayInline, children: [exitMenu]))\\n    return items\"]],\"dm/ios/Sources/DmGameMenu.h\":[[\"void *dm_game_menu(void);   // GameMenu.swift: a retained UIMenu, rebuilt each time it opens\",\"void *dm_game_menu(void);   // GameMenu.swift: a retained UIMenu, rebuilt each time it opens\\nvoid front_cup_quit(void);   // confirmed quit: flush committed saves and use native host shutdown\"]],\"dm/ios/Sources/front_ios.m\":[[\"static CAMetalLayer *g_layer;\",\"// Use the same native graceful shutdown as program handoffs and SIGTERM.\\nextern void dm_host_shutdown(const char *why);\\nvoid front_cup_quit(void) {\\n    static _Atomic int requested;\\n    if (atomic_exchange(&requested, 1)) return;\\n    LOG(\\\"CH2iOS: user confirmed quit; flushing committed saves\\\");\\n    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{\\n        if (!save_sync_flush(3000)) LOG(\\\"CH2iOS: cloud sync pending; local committed save retained\\\");\\n        dm_host_shutdown(\\\"CH2iOS menu quit\\\");\\n    });\\n}\\n\\nstatic CAMetalLayer *g_layer;\"],[\"#include \\\"save_sync.h\\\"\",\"#include \\\"save_sync.h\\\"\\n#include \\\"cup_resolution.h\\\"\"],[\"    if (!CGSizeEqualToSize(l.drawableSize, px)) { l.drawableSize = px; dm_fstep_settle(); }\",\"    // This is the real Metal drawable; CoreAnimation fits it to the physical screen.\\n    // Keep the upstream external-TV size limit; the phone uses the explicit preset.\\n    if (self.maxPixelWidth <= 0 && self.bounds.size.width > 0 && self.bounds.size.height > 0) {\\n        int rw,rh; cup_resolution(getenv(\\\"DM_CUP_RESOLUTION\\\"), &rw, &rh);\\n        px = CGSizeMake(rw,rh);\\n    }\\n    if (!CGSizeEqualToSize(l.drawableSize, px)) {\\n        l.drawableSize = px; dm_fstep_settle();\\n        LOG(\\\"CH2iOS: actual Metal output framebuffer %.0fx%.0f (guest render size separately reported by NVN WindowInitialize)\\\", l.drawableSize.width, l.drawableSize.height);\\n    }\"],[\"    if (!env || !g_root.game) return false;\",\"    if (!env || !g_root.game) return false;\\n    if (!strcmp(env, \\\"DM_HDR\\\")) {\\n        if (value) {\\n            extern void mtl_hdr_set_requested(int);\\n            int mode = atoi(value) == 1 ? 1 : 0;\\n            mtl_hdr_set_requested(mode);\\n            screen_refresh();\\n            LOG(\\\"CH2iOS: HDR output %s; real EDR headroom determines highlight range\\\", mode ? \\\"BT.2446 EDR\\\" : \\\"SDR\\\");\\n        }\\n        return true;\\n    }\"],[\"    if (s) mtl_present_edr((float)s.potentialEDRHeadroom, (float)s.currentEDRHeadroom);\",\"    if (s) {\\n        float potential=(float)s.potentialEDRHeadroom, live=(float)s.currentEDRHeadroom;\\n        mtl_present_edr(potential, live);\\n        static float lastPotential=-1,lastLive=-1;\\n        if (potential > lastPotential+0.10f || potential < lastPotential-0.10f || live > lastLive+0.10f || live < lastLive-0.10f) {\\n            LOG(\\\"CH2iOS HDR: actual EDR potential %.2f, current %.2f (%s)\\\", potential, live, live>1.01f ? \\\"extended highlights available\\\" : \\\"SDR-range at this instant\\\");\\n            lastPotential=potential; lastLive=live;\\n        }\\n    }\"],[\"#import <QuartzCore/CAMetalLayer.h>\",\"#import <QuartzCore/CAMetalLayer.h>\\n#import <QuartzCore/QuartzCore.h>\"],[\"static void screen_refresh(void);\",\"static void screen_refresh(void);\\nstatic void cup_hdr_prepare(void);\"],[\"    g_layer = (CAMetalLayer *)self.game.layer;\",\"    g_layer = (CAMetalLayer *)self.game.layer;\\n    cup_hdr_prepare();\"],[\"static int g_hdr_mode;   // main thread: the mode the layer has\",\"static int g_hdr_mode;   // main thread: the mode the layer has\\nextern void mtl_cup_hdr_system_active(int on);\\nstatic void cup_hdr_apply(CAMetalLayer *layer, int mode) {\\n    if (!layer) return;\\n    const char *setting = getenv(\\\"DM_CUP_HDR_SYSTEM\\\");\\n    // The runtime layer mode reflects the live HDR switch; DM_HDR in the launch environment may be stale.\\n    BOOL system = mode && (!setting || strcmp(setting,\\\"0\\\"));\\n    [CATransaction begin];\\n    [CATransaction setDisableActions:YES];\\n    front_hdr_layer_apply(layer, mode);\\n    // The synthesized BT.2446 HDR content is mastered at 1000 nits.\\n    // Match the present shader's paper white of 203 nits.\\n    layer.EDRMetadata = system ? [CAEDRMetadata HDR10MetadataWithMinLuminance:0.005 maxLuminance:1000 opticalOutputScale:203] : nil;\\n    [CATransaction commit];\\n    mtl_cup_hdr_system_active(system && layer.EDRMetadata != nil);\\n    LOG(\\\"CH2iOS HDR: %s; metadata %s; wants EDR %d\\\", system ? \\\"system tone mapping, content peak 1000 nits\\\" : \\\"live display headroom tone mapping\\\", layer.EDRMetadata ? \\\"present\\\" : \\\"absent\\\", (int)layer.wantsExtendedDynamicRangeContent);\\n}\\nstatic void cup_hdr_prepare(void) {\\n    const char *requested = getenv(\\\"DM_HDR\\\");\\n    UIScreen *s = g_layer ? (g_root.game ?: g_root.view).window.windowScene.screen : nil;\\n    if (requested && !strcmp(requested,\\\"1\\\") && s && s.potentialEDRHeadroom > 1.0) {\\n        atomic_store(&g_hdr_want,1);\\n        g_hdr_mode=1;\\n        cup_hdr_apply(g_layer,1);\\n        screen_refresh();\\n    }\\n}\"],[\"        front_hdr_layer_apply(g_layer, m);\",\"        cup_hdr_apply(g_layer, m);\"]],\"dm/host/hle_oe.c\":[[\"#include \\\"front.h\\\"\",\"#include \\\"front.h\\\"\\n#include \\\"cup_resolution.h\\\"\"],[\"    if (w) *w = con ? tw : 1280; if (h) *h = con ? th : 720;\",\"#if TARGET_OS_IPHONE\\n    // Give Unity the chosen display dimensions if it queries nn::oe. This is\\n    // a request, not proof that its own render targets were resized.\\n    const char *cup_res = getenv(\\\"DM_CUP_RESOLUTION\\\");\\n    if (cup_res && *cup_res) {\\n        int rw,rh; cup_resolution(cup_res,&rw,&rh);\\n        if (w) *w=rw; if (h) *h=rh;\\n        static atomic_int cup_reported;\\n        if (!atomic_exchange(&cup_reported,1))\\n            LOG(\\\"CH2iOS: guest requested display %dx%d; verify actual NVN swapchain size\\\",rw,rh);\\n        return;\\n    }\\n#endif\\n    if (w) *w = con ? tw : 1280; if (h) *h = con ? th : 720;\"]],\"dm/games/settings.tsv\":[[\"DM_FPS_TARGET\\tchoice\\t30=30 fps,40=40 fps?fixups:FRAME_STEP_120,60=60 fps,120=120 fps?DM_GAME_FPS_MAX==120\\tDM_GAME_FPS_TARGET\\tDM_GAME_FPS_TARGET!=0\\tGame\\tFrame rate\\t\\tlevel=basic\",\"DM_FPS_TARGET\\tchoice\\t30=30 FPS,60=60 FPS,120=120 FPS (experimental)?DM_GAME_FPS_MAX==120\\t60\\talways\\tGame\\tTaxa de quadros\\t120 FPS usa o controle de VSync da Unity e reduz para 60 quando necessario. Requer tela de 120 Hz. Reinicie o jogo para alterar.\\tlevel=basic\"],[\"DM_RENDER_SCALE\\trange\\t0.5:1.0:0.05\\t1.0\\tfixups:RENDER_SCALE\\tGame\\tRender scale\\t\\tlevel=basic\",\"DM_CUP_RESOLUTION\\tchoice\\t480=SD,720=HD,1080=FHD,1440=2K,2160=4K\\t1080\\tplatform:ios\\tGame\\tResolucao de saida\\tSD 854x480 / HD 1280x720 / FHD 1920x1080 / 2K 2560x1440 / 4K 3840x2160. Saida Metal real; renderizacao interna ainda limitada pela Unity. Reinicie o jogo para alterar.\\tlevel=basic\"],[\"DM_HDR\\tchoice\\t0=Off,1=BT.2446,2=Game's HDR?vi-hdr\\t0\\talways\\tGame\\tHDR\\tBrighter picture on an HDR (EDR) screen. A brighter screen uses more power.\",\"DM_HDR\\tchoice\\t0=Desligado,1=HDR (EDR BT.2446)\\t0\\talways\\tGame\\tHDR\\tConversao SDR para HDR em Metal RGBA16Float. Depende da margem EDR real da tela; Cuphead nao produz HDR nativo.\\tlevel=basic\\nDM_CUP_HDR_SYSTEM\\tchoice\\t0=Adaptativo (EDR atual),1=Sistema iOS (HDR1000)\\t1\\tplatform:ios\\tGame\\tMapeamento HDR\\tSistema iOS usa metadata HDR e pico do conteudo de 1000 nits; brilho real depende da tela. Reinicie o jogo.\\tneeds=DM_HDR=1;level=basic\"],[\"DM_PRESENT_SNAP\\ttoggle\\t-\\tDM_GAME_PRESENT_SNAP\\tgfxapi:nvn\\tPerformance\\tFrame buffering\\tUp to one frame more display latency.\",\"DM_PRESENT_SNAP\\ttoggle\\t-\\tDM_GAME_PRESENT_SNAP\\tgfxapi:nvn\\tPerformance\\tFrame buffering\\tUp to one frame more display latency.\\nDM_PRESENT_LATCH\\ttoggle\\t-\\t0\\tplatform:ios&gfxapi:nvn\\tPerformance\\tBaixa latencia (experimental)\\tTenta apresentar o quadro mais recente. Reinicie para aplicar.\\tlevel=basic\\nDM_PRESENT_DRAIN\\ttoggle\\t-\\t0\\tplatform:ios&gfxapi:nvn\\tPerformance\\tDrenar fila de apresentacao (experimental)\\tReduz quadros acumulados quando o jogo sustenta a taxa. Reinicie para aplicar.\"]],\"dm/gfx/nvn/nvn_mtl.m\":[[\"#define HDR_ITM_MAX 10000.0\",\"#define HDR_ITM_MAX 10000.0\\n// Use the content mastering peak only when the layer installed matching HDR metadata.\\nstatic _Atomic int g_cup_hdr_system;\\nvoid mtl_cup_hdr_system_active(int on) { atomic_store(&g_cup_hdr_system,on != 0); }\"],[\"static double hdr_itm_lhdr(void) {\\n    double h = g_hdr_test_peak;\",\"static double hdr_itm_lhdr(void) {\\n    if (atomic_load(&g_cup_hdr_system) && hdr_mode() == 1) return 1000.0;\\n    double h = g_hdr_test_peak;\"],[\"l >= HDR_ITM_MAX ? \\\"the PQ limit of 10000 nits\\\" : \\\"the screen's headroom x 203\\\");\",\"atomic_load(&g_cup_hdr_system) && hdr_mode() == 1 ? \\\"content mastering peak; iOS system tone mapping\\\" : l >= HDR_ITM_MAX ? \\\"the PQ limit of 10000 nits\\\" : \\\"the screen's headroom x 203\\\");\"]]}")
HEADER="#pragma once\n#include <stdlib.h>\n#include <string.h>\n// Returns the requested 16:9 output / guest display size, never a viewport zoom.\n// 854x480 is the nearest even width to 16:9 at 480 lines.\nstatic inline void cup_resolution(const char *value, int *w, int *h) {\n    int x=1920,y=1080;\n    if (value && !strcmp(value,\"480\")) { x=854; y=480; }\n    else if (value && !strcmp(value,\"720\")) { x=1280; y=720; }\n    else if (value && !strcmp(value,\"1440\")) { x=2560; y=1440; }\n    else if (value && !strcmp(value,\"2160\")) { x=3840; y=2160; }\n    if (w) *w=x; if (h) *h=y;\n}\n"
def apply(engine):
    engine=Path(engine)
    pending=[]
    for name,changes in EDITS.items():
        p=engine/name
        s=p.read_text(encoding="utf-8")
        for old,new in changes:
            if s.count(old)!=1:
                raise RuntimeError("Player feature anchor mismatch: "+name+" "+old[:100])
            s=s.replace(old,new,1)
        pending.append((p,s))
    for p,s in pending:
        p.write_text(s,encoding="utf-8")
        print("CH2iOS player features:",p.name,flush=True)
    (engine/"dm/host/cup_resolution.h").write_text(HEADER,encoding="utf-8")
def fps_profile(text):
    # Only the runtime limit changes. No shader or rewrite settings change.
    rows=text.splitlines(keepends=True)
    hits=[i for i,line in enumerate(rows) if line.split("\t",1)[0]=="fps_max"]
    if len(hits)>1:raise RuntimeError("Ambiguous fps_max in active profile")
    if hits:
        rows[hits[0]]="fps_max\t120\n"
        return "".join(rows)
    return text.rstrip("\n")+"\nfps_max\t120\n"

@contextmanager
def packing_profile(engine,work,env,title):
    """Only after the original shader pipeline completed, temporarily set the
    actual profile read by Xcode, including a Linux-derived profile if selected.
    Verify the upstream shader digest before and after; restore the exact bytes
    regardless of the packaging result. Never update split or derived keys."""
    engine=Path(engine); work=Path(work)
    if title!="0100A5C00D162000" or env.get("GAME")!=title:
        raise RuntimeError("Player feature profile must be Cuphead")
    game_py=engine/"dm/games/game.py"
    chain_py=engine/"dm/gfx/tools/dmsh_chain.py"
    runtime_env=dict(env,DM_GAME=title)
    def query(*args):
        return subprocess.check_output([sys.executable,*map(str,args)],env=runtime_env,text=True).strip()
    active=Path(query(game_py,"dir",title)).resolve()
    if active.name!=title or not any(active.is_relative_to(root.resolve()) for root in (work,engine/"dm/games")):
        raise RuntimeError("Unexpected active Cuphead profile: "+str(active))
    profile=active/"game.tsv"
    original=profile.read_bytes()
    digest_before=query(chain_py,"--inputs")
    if len(digest_before)!=12 or any(c not in "0123456789abcdef" for c in digest_before):
        raise RuntimeError("Invalid shader input digest "+digest_before)
    try:
        profile.write_text(fps_profile(original.decode("utf-8")),encoding="utf-8")
        digest_after=query(chain_py,"--inputs")
        if digest_after!=digest_before:
            raise RuntimeError("Late player settings changed shader inputs")
        with tempfile.TemporaryDirectory() as td:
            header=Path(td)/"game.h"
            query(game_py,"header",title,header)
            if "#define DM_GAME_FPS_MAX 120" not in header.read_text().splitlines():
                raise RuntimeError("Actual Xcode profile did not enable 120 FPS")
        print("CH2iOS: cache-safe final packaging, shader inputs unchanged",digest_before,"fps_max=120",flush=True)
        yield
    finally:
        profile.write_bytes(original)
        if profile.read_bytes()!=original:
            raise RuntimeError("Failed to restore original profile bytes")

def validate_launcher(data):
    rows={s["env"]:s for s in data["settings"]}
    for key,expected in {
        "DM_FPS_TARGET":["30","60","120"],
        "DM_CUP_RESOLUTION":["480","720","1080","1440","2160"],
        "DM_HDR":["0","1"],
        "DM_CUP_HDR_SYSTEM":["0","1"],
    }.items():
        got=[x[0] for x in rows.get(key,{}).get("options",[])]
        if got!=expected:raise RuntimeError("IPA launcher options mismatch "+key+": "+repr(got))
    print("IPA launcher: verified resolution / FPS / HDR options",flush=True)

def selftest():
    assert not any(k.endswith("/game.tsv") for k in EDITS)
    assert fps_profile("depth_mode\tzero\n")=="depth_mode\tzero\nfps_max\t120\n"
    assert fps_profile("fps_max\t60\n")=="fps_max\t120\n"
    assert fps_profile(fps_profile("depth_mode\tzero\n"))==fps_profile("depth_mode\tzero\n")
    with tempfile.TemporaryDirectory() as td:
        d=Path(td); (d/"cup_resolution.h").write_text(HEADER)
        (d/"test.c").write_text('#include "cup_resolution.h"\n#include <assert.h>\nint main(void){int w,h;const char *v[]={"480","720","1080","1440","2160","bad",0};int x[]={854,1280,1920,2560,3840,1920,1920};int y[]={480,720,1080,1440,2160,1080,1080};for(int i=0;i<7;i++){cup_resolution(v[i],&w,&h);assert(w==x[i]&&h==y[i]);}return 0;}\n')
        subprocess.run(["cc","-std=c11",str(d/"test.c"),"-o",str(d/"test")],check=True)
        subprocess.run([str(d/"test")],check=True)
    print("Five exact resolution presets and invalid-value fallback verified")
def check_ios_sdk():
    """Compile the actual HDR metadata expressions against the selected iOS SDK
    before downloading any game data, rather than testing a mock API."""
    src=next(new for _,new in EDITS["dm/ios/Sources/front_ios.m"] if "static void cup_hdr_apply(" in new)
    assert ".edrMetadata" not in src
    lines=[line.strip() for line in src.splitlines() if ".EDRMetadata" in line]
    if len(lines)!=3:raise RuntimeError("Expected three HDR SDK expressions")
    assignment=lines[0]
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-path"],text=True).strip()
    code="#import <QuartzCore/QuartzCore.h>\n#import <Metal/Metal.h>\nvoid check(CAMetalLayer *layer, BOOL system) {\n"+assignment+"\n(void)(system && layer.EDRMetadata != nil);\n(void)(layer.EDRMetadata ? \"present\" : \"absent\");\n}\n"
    with tempfile.TemporaryDirectory() as td:
        path=Path(td)/"hdr-sdk-check.m";path.write_text(code)
        subprocess.run(["xcrun","--sdk","iphoneos","clang","-target","arm64-apple-ios26.0","-isysroot",sdk,"-fobjc-arc","-fsyntax-only","-Werror=objc-method-access",str(path)],check=True)
    print("CH2iOS: actual HDR metadata expressions verified against selected iOS SDK",flush=True)
if __name__=="__main__":
    if sys.argv[1:]==["--check-ios-sdk"]:check_ios_sdk()
    else:selftest()

