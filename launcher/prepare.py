#!/usr/bin/env python3
"""Apply the SSSS2iOS launcher to a separate checkout of the pinned host.
No network, no workflow dispatch. Run before CMake in the next IPA build."""
import argparse,pathlib,subprocess,shutil

PIN="4a7da07447e59f02491484c17e4b35543f50f3dd"
HERE=pathlib.Path(__file__).resolve().parent
def replace(s,old,new):
    if s.count(old)!=1:raise RuntimeError("Expected one pinned anchor: "+old[:100])
    return s.replace(old,new,1)
def apply(kit):
    pin=subprocess.check_output(["git","-C",str(kit),"rev-parse","HEAD"],text=True).strip()
    if pin!=PIN:raise RuntimeError("Unsupported host revision: "+pin)
    folder=kit/"host/launcher"
    ui=folder/"launcher_ui.cpp";header=folder/"launcher_ui.h";canvas=folder/"launcher_canvas.h"
    u=ui.read_text();h=header.read_text();c=canvas.read_text()
    if 'SSSS_COSMOS_LAUNCHER' in u:
        print("SSSS_COSMOS_LAUNCHER already applied");return
    c=replace(c,"    const uint8_t *pixels() const {","    bool bgra() const { return bgra_; }\n    uint8_t *mutable_pixels() { return px_.data(); }\n    const uint8_t *pixels() const {")
    h=replace(h,"enum class Screen { Main, Manage, Importing, Message };","enum class Screen { Main, Manage, Importing, Message, Settings, Session };")
    h=replace(h,"    kQuit,\n    kUseCandidate = 100,","    kQuit,\n    kCosmosSettings = 40, kCosmosRefresh, kSession, kSendLog, kCosmosHDR, kCosmosSimple, kCosmosHUD,\n    kResolution0 = 50, kRate0 = 55, kPresetLight = 58, kPresetEven, kPresetFull,\n    kUseCandidate = 100,")
    h=replace(h,'#include "launcher_canvas.h"\n','#include "launcher_canvas.h"\n#include "../ssss_paint.h"\n')
    h=replace(h,"    void draw(Canvas &canvas, int scale);\n",
"""    void draw(Canvas &canvas, int scale);
    struct Insets { float left = 0, top = 0, right = 0, bottom = 0; };
    // Canvas pixels the screen's corners and its island take.
    void set_safe(Insets i) {
        if (i.left != safe_.left || i.top != safe_.top || i.right != safe_.right || i.bottom != safe_.bottom)
            dirty_ = true;
        safe_ = i;
    }
    void set_layered(bool on) { layered_ = on; } // the host draws the sky underneath
""")
    h=replace(h,"    double countdown_ = 0;","""    double countdown_ = 0;
    struct Session { // the last match, written by the presenter (play-stats.h)
        bool valid = false;
        long long started = 0;
        double seconds = 0, worst = 0, step = 0;
        int mode = 0, fps = 1, hdr = 0, steady = 0, hitches = 0, heat = 0;
        float average = 0;
        std::vector<float> series;
    } session_;
    struct { float u = 1, x = 0, y = 0, w = 0, head = 0, panel = 0, body = 0; } page_;
    Insets safe_;
    bool layered_ = false, pad_ = false;
    int cosmos_resolution_ = 2, cosmos_fps_ = 1;
    bool cosmos_hdr_ = false, cosmos_hud_ = false, cosmos_simple_ = true;
    void cosmos_load();
    void cosmos_save();
    std::string cosmos_log() const;
    bool cosmos_choose(int id);
    bool cosmos_chosen(int id) const;
    int cosmos_beside(int dx, int dy) const;
    void draw_session(paint::Paint &p, float x, float y, float w, float u);""")
    h=replace(h,"std::string human_bytes(uint64_t bytes);","std::string human_bytes(uint64_t bytes);\nvoid cosmos_launch_card(Canvas &canvas, bool layered);")
    u=replace(u,"#include <cstring>","#include <cstring>\n#include <cmath>\n#include <fstream>\n#include <utility>")
    u=replace(u,"    info_ = platform_.info();","    info_ = platform_.info();\n    cosmos_load();")
    u=replace(u,"    case Screen::Manage:\n",'''    case Screen::Settings:
        add(kPresetLight, "Light"); add(kPresetEven, "Balanced"); add(kPresetFull, "Full");
        for (int i = 0; i < 5; ++i) add(kResolution0 + i, "Resolution");
        for (int i = 0; i < 3; ++i) add(kRate0 + i, "FPS");
        add(kCosmosHDR, "HDR"); add(kCosmosSimple, "Simple counter"); add(kCosmosHUD, "Technical counter");
        add(kBack, "Back");
        break;
    case Screen::Session:
        add(kSendLog, "Send log", !cosmos_log().empty());
        add(kBack, "Back");
        break;
    case Screen::Manage:
        if (!info_.plays_in_place && status_.state != State::NotFound) {
            if (info_.can_pick_folder) add(kImportFolder, "Import again from a folder...");
            if (info_.can_pick_zip) add(kImportZip, "Import again from a ZIP...");
        }
''')
    # Importing again is a rare wish once the game is there: under "Arquivos".
    u=replace(u,"        } else {\n            const bool have = status_.state != State::NotFound;\n","        } else if (status_.state != State::Ready) {\n            const bool have = status_.state != State::NotFound;\n")
    u=replace(u,'        add(kManage, "Manage...");','        add(kCosmosSettings, "Settings");\n        add(kSession, "Last match");\n        add(kManage, "Manage...");')
    u=replace(u,'        add(kImportSaves, "Import saves...");\n','        add(kImportSaves, "Import saves...");\n        add(kCosmosRefresh, "Refresh");\n        add(kSendLog, "Send log", !cosmos_log().empty());\n')
    u=replace(u,"    switch (id) {\n    case kPlay:",'''    if (cosmos_choose(id))
        return;
    switch (id) {
    case kCosmosSettings: screen_ = Screen::Settings; focus_ = 0; rebuild(); break;
    case kSession: screen_ = Screen::Session; focus_ = 0; rebuild(); break;
    case kCosmosRefresh:
        evaluate(status_.root.empty() ? info_.import_root : status_.root);
        for (const auto &name : status_.missing)
            fprintf(stderr, "[diagnostic] missing=%s\\n", name.c_str());
        rebuild();
        show(status_.state == State::Ready ? "Tudo certo: os arquivos do jogo foram conferidos."
                                           : "Os arquivos do jogo não estão completos. Importe o jogo de novo.");
        break;
    case kSendLog: {
        Picked p;
        p.path = cosmos_log();
        p.name = "log";
        if (!p.path.empty())
            platform_.export_ready(p);
        break;
    }
    case kPlay:''')
    u=replace(u,"    const int n = int(buttons_.size());\n    dirty_ = true;\n","    const int n = int(buttons_.size());\n    dirty_ = true;\n    pad_ = true;\n")
    for name,x,y in (("Up",0,-1),("Down",0,1)):
        u=replace(u,f"    case Key::{name}:\n",f"    case Key::{name}:\n        if (const int j = cosmos_beside({x}, {y}); j >= 0) {{\n            focus_ = j;\n            break;\n        }}\n")
    for name,x in (("Left",-1),("Right",1)):
        u=replace(u,f"    case Key::{name}:\n",f"    case Key::{name}:\n        if (const int j = cosmos_beside({x}, 0); j >= 0) {{\n            focus_ = j;\n            break;\n        }}\n        move({x});\n        break;\n")
    u=replace(u,"void Launcher::pointer(int x, int y, bool pressed) {\n","void Launcher::pointer(int x, int y, bool pressed) {\n    dirty_ = dirty_ || pad_ || !pressed;\n    pad_ = false;\n")
    u=replace(u,"    if (options.auto_play > 0)", "    if (options.auto_play > 0)") if "    if (options.auto_play > 0)" in u else u
    begin=u.index("void Launcher::layout(")
    end=u.index("} // namespace launcher",begin)
    u=u[:begin]+'// SSSS_COSMOS_LAUNCHER\n#include "ssss_cosmos.inc"\n\n'+u[end:]
    sdl=folder/"launcher_sdl.cpp";sd=sdl.read_text()
    sd=replace(sd,"    if (options.auto_play > 0)\n        launcher.set_auto_play(options.auto_play);","    // SSSS2iOS always waits for an explicit Play action.")
    cm=kit/"CMakeLists.txt";cmtext=cm.read_text()
    cmtext+='\n# SSSS2iOS native launcher typography\nif(IOS AND TARGET recomp_app)\n target_link_libraries(recomp_app PRIVATE "-framework CoreGraphics" "-framework CoreText")\nendif()\n'
    # All anchors checked before modifying any source.
    shutil.copyfile(HERE/"theme.inc",folder/"ssss_cosmos.inc")
    shutil.copyfile(HERE/"paint.h",kit/"host/ssss_paint.h")
    tests=kit/"host/tests/launcher_tests.cpp";t=tests.read_text()
    # A ready game offers a new import under "Arquivos", not on the main page.
    t=replace(t,"    CHECK(has_button(l, kPlay) && has_button(l, kImportFolder));\n",
"""    CHECK(has_button(l, kPlay) && has_button(l, kSession) && !has_button(l, kImportFolder));
    l.activate(kManage);
    CHECK(has_button(l, kImportFolder) && has_button(l, kImportZip));
    CHECK(!fp.exported);
    l.activate(kSendLog); // no log yet: nothing to send
    CHECK(!fp.exported);
    l.activate(kBack);
    write_file(dir + "/Documents/log.prev.txt", "log");
    l.activate(kSession);
    l.activate(kSendLog);
    CHECK(fp.exported == 1);
    l.activate(kBack);
    // Settings: both counters, each on its own, and a file of the older format.
    write_file(fp.pi.profile_dir + "/ssss-display-request.txt", "3 2 1 1 2\\n");
    write_file(fp.pi.profile_dir + "/ssss-last-session.txt",
               "SSSS_SESSION 1 1700000000 600 2 1 0 54.3 81 7 410 2\\n2 3 50.0 58.1 55.0\\n");
    {
        Launcher set(s, fp);
        set.start("");
        const auto saved = [&] { return read_file(fp.pi.profile_dir + "/ssss-display-request.txt"); };
        set.activate(kCosmosSettings);
        CHECK(set.screen() == Screen::Settings);
        set.activate(kCosmosSimple);
        CHECK(saved() == "3 2 1 1 3 0\\n");
        set.activate(kCosmosHUD);
        CHECK(saved() == "3 2 1 0 3 0\\n");
        set.activate(kCosmosSimple);
        CHECK(saved() == "3 2 1 0 3 1\\n");
        set.activate(kPresetEven);
        set.activate(kRate0);
        set.activate(kResolution0 + 4);
        CHECK(saved() == "4 0 0 0 3 1\\n");
        for (auto size : {std::pair<int, int>{1206, 2622}, {2622, 1206}, {640, 1136}, {2048, 2732}}) {
            Canvas page;
            page.resize(size.first, size.second, true);
            for (int id : {0, int(kCosmosSettings), int(kSession), int(kManage)}) {
                set.activate(kBack);
                if (id)
                    set.activate(id);
                set.draw(page, 1);
                const std::vector<Button> bs = set.buttons();
                for (size_t i = 0; i < bs.size(); ++i) {
                    const Rect a = bs[i].rect;
                    CHECK(a.w > 0 && a.h > 0 && a.x >= 0 && a.y >= 0 && a.x + a.w <= page.width() &&
                          a.y + a.h <= page.height());
                    for (size_t j = 0; j < i; ++j) {
                        const Rect b = bs[j].rect;
                        CHECK(a.x >= b.x + b.w || b.x >= a.x + a.w || a.y >= b.y + b.h || b.y >= a.y + a.h);
                    }
                }
                for (Key k : {Key::Down, Key::Down, Key::Right, Key::Up, Key::Left, Key::Next}) {
                    set.key(k);
                    CHECK(set.focus() >= 0 && set.focus() < int(bs.size()));
                }
            }
        }
    }
""")
    a='    fp.next = {Picked{dir + "/empty", "", false, ""}};\n'
    t=replace(t,a,a+"    l.activate(kManage);\n")
    a='    remove_tree(dir + "/Documents/My Copy");\n    l.activate(kImportFolder);\n'
    t=replace(t,a,a.replace("    l.activate(kImp","    l.activate(kManage);\n    l.activate(kImp"))
    a="    l.activate(kOk);\n    l.activate(kImportZip);\n"
    t=replace(t,a,"    l.activate(kOk);\n    l.activate(kManage);\n    l.activate(kImportZip);\n")
    tests.write_text(t)
    canvas.write_text(c);header.write_text(h);ui.write_text(u);sdl.write_text(sd);cm.write_text(cmtext)
    print("SSSS_COSMOS_LAUNCHER applied; compile and test using existing host build")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True)
    apply(p.parse_args().kit.resolve())
