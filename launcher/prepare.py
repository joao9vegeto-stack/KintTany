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
    h=replace(h,"enum class Screen { Main, Manage, Importing, Message };","enum class Screen { Main, Manage, Importing, Message, Settings, Diagnostics };")
    h=replace(h,"    kQuit,\n    kUseCandidate = 100,","    kQuit,\n    kCosmosSettings = 40, kCosmosRefresh, kCosmosDiagnostics, kCosmosResolution, kCosmosFPS, kCosmosHDR, kCosmosHUD,\n    kUseCandidate = 100,")
    h=replace(h,"    double countdown_ = 0;","    double countdown_ = 0;\n    int cosmos_resolution_=2, cosmos_fps_=1;\n    bool cosmos_hdr_=false, cosmos_hud_=true;\n    void cosmos_load();\n    void cosmos_save();")
    u=replace(u,"#include <cstring>","#include <cstring>\n#include <cmath>\n#include <fstream>\n#include <utility>\n#if defined(__APPLE__)\n#include <TargetConditionals.h>\n#if TARGET_OS_IOS\n#include <CoreGraphics/CoreGraphics.h>\n#include <CoreText/CoreText.h>\n#endif\n#endif")
    u=replace(u,"    info_ = platform_.info();","    info_ = platform_.info();\n    cosmos_load();")
    u=replace(u,"    case Screen::Manage:\n        add(kExportSaves",'''    case Screen::Settings:
        add(kCosmosResolution,"Resolution");add(kCosmosFPS,"FPS");add(kCosmosHDR,"HDR");add(kCosmosHUD,"FPS HUD");add(kBack,"Back");break;
    case Screen::Diagnostics:
        add(kCosmosRefresh,"Refresh");add(kBack,"Back");break;
    case Screen::Manage:
        add(kExportSaves''')
    u=replace(u,'        add(kManage, "Manage...");','        add(kCosmosSettings,"Settings");\n        add(kCosmosRefresh,"Refresh");\n        add(kCosmosDiagnostics,"Diagnostics");\n        add(kManage, "Manage...");')
    u=replace(u,"    switch (id) {\n    case kPlay:",'''    switch (id) {
    case kCosmosSettings: screen_=Screen::Settings;focus_=0;rebuild();break;
    case kCosmosDiagnostics: screen_=Screen::Diagnostics;focus_=0;rebuild();break;
    case kCosmosRefresh: evaluate(status_.root.empty()?info_.import_root:status_.root);rebuild();break;
    case kCosmosResolution: cosmos_resolution_=(cosmos_resolution_+1)%5;cosmos_save();break;
    case kCosmosFPS: cosmos_fps_=(cosmos_fps_+1)%3;cosmos_save();break;
    case kCosmosHDR: cosmos_hdr_=!cosmos_hdr_;cosmos_save();break;
    case kCosmosHUD: cosmos_hud_=!cosmos_hud_;cosmos_save();break;
    case kPlay:''')
    u=replace(u,"    if (options.auto_play > 0)", "    if (options.auto_play > 0)") if "    if (options.auto_play > 0)" in u else u
    begin=u.index("void Launcher::layout(")
    end=u.index("} // namespace launcher",begin)
    prefs=r'''
// The host reads this file at Play (host/sdl/main.cpp). The fifth number, 2, marks a
// file written since FPS and HDR work: before, 30 FPS was only the untouched default.
void Launcher::cosmos_load(){
    if(info_.profile_dir.empty())return;
    std::ifstream f(info_.profile_dir+"/ssss-display-request.txt");
    int a=2,b=1,hdr=0,hud=1,format=0;
    if(f>>a>>b>>hdr>>hud){cosmos_resolution_=std::clamp(a,0,4);cosmos_fps_=std::clamp(b,0,2);cosmos_hdr_=hdr!=0;cosmos_hud_=hud!=0;
        if(!(f>>format)||format<2){cosmos_fps_=1;cosmos_hdr_=false;}}
}
void Launcher::cosmos_save(){
    if(info_.profile_dir.empty())return;
    const std::string file=info_.profile_dir+"/ssss-display-request.txt",tmp=file+".tmp";
    {std::ofstream f(tmp,std::ios::trunc);f<<cosmos_resolution_<<" "<<cosmos_fps_<<" "<<int(cosmos_hdr_)<<" "<<int(cosmos_hud_)<<" 2\n";if(!f)return;}
    if(std::rename(tmp.c_str(),file.c_str())!=0)std::remove(tmp.c_str());
}
'''
    u=u[:begin]+"// SSSS_COSMOS_LAUNCHER\n"+prefs+'\n#include "ssss_cosmos.inc"\n\n'+u[end:]
    sdl=folder/"launcher_sdl.cpp";sd=sdl.read_text()
    sd=replace(sd,"    if (options.auto_play > 0)\n        launcher.set_auto_play(options.auto_play);","    // SSSS2iOS always waits for an explicit Play action.")
    cm=kit/"CMakeLists.txt";cmtext=cm.read_text()
    cmtext+='\n# SSSS2iOS native launcher typography\nif(IOS AND TARGET recomp_app)\n target_link_libraries(recomp_app PRIVATE "-framework CoreGraphics" "-framework CoreText")\nendif()\n'
    # All anchors checked before modifying any source.
    shutil.copyfile(HERE/"theme.inc",folder/"ssss_cosmos.inc")
    canvas.write_text(c);header.write_text(h);ui.write_text(u);sdl.write_text(sd);cm.write_text(cmtext)
    print("SSSS_COSMOS_LAUNCHER applied; compile and test using existing host build")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True)
    apply(p.parse_args().kit.resolve())
