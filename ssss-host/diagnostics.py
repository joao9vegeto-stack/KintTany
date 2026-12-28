#!/usr/bin/env python3
"""Persistent iOS session logs and explicit first-boot file checks."""
import argparse,pathlib
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned diagnostic seam changed: "+a[:120])
    return s.replace(a,b,1)
def patch(p,edits):
    s=p.read_text()
    for a,b in edits:s=rep(s,a,b)
    p.write_text(s)
def main(k):
    patch(k/"host/sdl/platform_ui_ios.mm",[
        ('#include <string>','#include <string>\n#include <unistd.h>\n#include <fcntl.h>\n#include <ctime>\n#include <cstdlib>\n#include <vector>'),
        ('void platform_ui_init_hints() {',r'''// Begin logging before game path resolution and SDL initialization.
// One unique file per launch; never overwrite the previous crash log.
void ssss_ios_session_log() {
    @autoreleasepool {
        const std::string docs=documents_dir();
        if(docs.empty())return;
        std::error_code ec;
        fs::create_directories(docs,ec);
        if(ec)return;
        time_t now=time(nullptr);struct tm stamp{};gmtime_r(&now,&stamp);
        char date[32];strftime(date,sizeof date,"%Y%m%d-%H%M%S",&stamp);
        std::string path=docs+"/SSSS2iOS-"+date+"-XXXXXX.log";
        std::vector<char> writable(path.begin(),path.end());writable.push_back(0);
        int fd=mkstemps(writable.data(),4);
        if(fd<0){perror("SSSS2iOS log open");return;}
        fflush(stdout);fflush(stderr);
        if(dup2(fd,STDERR_FILENO)<0){close(fd);return;}
        if(dup2(fd,STDOUT_FILENO)<0)perror("stdout redirection");
        if(fd>2)close(fd);
        setvbuf(stdout,nullptr,_IONBF,0);setvbuf(stderr,nullptr,_IONBF,0);
        NSBundle *bundle=NSBundle.mainBundle;
        NSProcessInfo *proc=NSProcessInfo.processInfo;
        UIDevice *device=UIDevice.currentDevice;
        fprintf(stderr,"SSSS2iOS diagnostic session UTC=%s\nlog=%s\n",date,writable.data());
        NSString *build=[bundle objectForInfoDictionaryKey:@"CFBundleVersion"];
        NSString *commit=[bundle objectForInfoDictionaryKey:@"SSSSBuildCommit"];
        fprintf(stderr,"build=%s commit=%s ios=%s model=%s memory_bytes=%llu thermal=%ld low_power=%d\n",
            build.UTF8String ?: "unknown",commit.UTF8String ?: "unknown",
            device.systemVersion.UTF8String,device.model.UTF8String,
            (unsigned long long)proc.physicalMemory,(long)proc.thermalState,int(proc.lowPowerModeEnabled));
        fprintf(stderr,"documents=%s\nexpected_game_folder=%s/game\n",docs.c_str(),docs.c_str());
        fflush(stderr);
        // SDL's logging backend can otherwise send messages only to unified logging.
        SDL_SetLogOutputFunction([](void*,int category,SDL_LogPriority priority,const char *message){
            fprintf(stderr,"[SDL %d/%d] %s\n",category,int(priority),message?message:"");
        },nullptr);
        NSNotificationCenter *nc=NSNotificationCenter.defaultCenter;
        [nc addObserverForName:UIApplicationDidReceiveMemoryWarningNotification object:nil queue:nil usingBlock:^(NSNotification *){
            fprintf(stderr,"[lifecycle] memory warning\n");
        }];
        [nc addObserverForName:NSProcessInfoThermalStateDidChangeNotification object:nil queue:nil usingBlock:^(NSNotification *){
            fprintf(stderr,"[lifecycle] thermal=%ld\n",(long)NSProcessInfo.processInfo.thermalState);
        }];
        [nc addObserverForName:UIApplicationDidEnterBackgroundNotification object:nil queue:nil usingBlock:^(NSNotification *){
            fprintf(stderr,"[lifecycle] background\n");
        }];
        [nc addObserverForName:UIApplicationWillEnterForegroundNotification object:nil queue:nil usingBlock:^(NSNotification *){
            fprintf(stderr,"[lifecycle] foreground\n");
        }];
    }
}
void platform_ui_init_hints() {''')])
    patch(k/"host/sdl/main.cpp",[
        ('int main(int argc, char **argv) {',r'''#if defined(__APPLE__)
#include <TargetConditionals.h>
#if TARGET_OS_IOS
extern void ssss_ios_session_log();
#endif
#endif
int main(int argc, char **argv) {
#if defined(__APPLE__) && TARGET_OS_IOS
    ssss_ios_session_log();
#endif
    fprintf(stderr,"[host] main entered\n");'''),
        ('    std::string exe = game.exe;',r'''    std::string exe = game.exe;
    fprintf(stderr,"[host] launcher returned exe=%s; beginning native initialization\n",exe.c_str());''')])
    patch(k/"host/launcher/launcher.cpp",[
        ('    OsStat st{};\n    os_stat(s.exe.c_str(), &st);',r'''    // This build uses the two flat CPK files from the verified extraction.
    // Validate their lengths, not a 9 GB hash on every startup.
    if(spec.executable=="SSSS.exe"){
        const struct {const char *name;uint64_t size;} assets[]={
            {"localize.cpk",5287539936ull},{"resource.cpk",3952789648ull}};
        for(const auto &a:assets){
            OsStat asset{};const std::string n=find_name(root,a.name);
            bool ok=!n.empty()&&os_stat(join(root,n).c_str(),&asset)==0&&!asset.is_dir&&uint64_t(asset.size)==a.size;
            fprintf(stderr,"[asset] %s bytes=%llu expected=%llu ok=%d\n",a.name,
                (unsigned long long)asset.size,(unsigned long long)a.size,int(ok));
            if(!ok)s.missing.push_back(a.name);
        }
    }
    OsStat st{};
    os_stat(s.exe.c_str(), &st);''')])
    patch(k/"host/launcher/launcher_ui.cpp",[
        ('    status_ = check(spec_, root, info_.plays_in_place ? info_.cache_file : "");',r'''    status_ = check(spec_, root, info_.plays_in_place ? info_.cache_file : "");
    fprintf(stderr,"[launcher] refresh root=%s state=%s digest=%s\n",root.c_str(),state_name(status_.state),status_.digest.c_str());'''),
        ('    status_ = best;',r'''    status_ = best;
    fprintf(stderr,"[launcher] start root=%s status=%s found=%zu\n",status_.root.c_str(),state_name(status_.state),found_.size());'''),
        ('void Launcher::show(const std::string &text) {',r'''void Launcher::show(const std::string &text) {
    fprintf(stderr,"[launcher] message=%s\n",text.c_str());'''),
        ('void Launcher::begin_import(const Picked &picked) {',r'''void Launcher::begin_import(const Picked &picked) {
    fprintf(stderr,"[launcher] import requested name=%s folder=%d\n",picked.name.c_str(),int(picked.tree));'''),
        ('    switch (outcome.result) {',r'''    fprintf(stderr,"[launcher] import result=%s copied=%llu skipped=%llu error=%s\n",
        import_result_name(outcome.result),(unsigned long long)outcome.files_copied,
        (unsigned long long)outcome.files_skipped,outcome.error.c_str());
    switch (outcome.result) {'''),
        ('    if (id != kDeleteData)\n        confirm_delete_ = false;',r'''    fprintf(stderr,"[launcher] action=%d label=%s\n",id,it->label.c_str());
    if (id != kDeleteData)
        confirm_delete_ = false;'''),
        ('case kCosmosDiagnostics: screen_=Screen::Diagnostics;focus_=0;rebuild();break;',r'''case kCosmosDiagnostics:
        fprintf(stderr,"[diagnostic] root=%s state=%s missing=%zu\n",status_.root.c_str(),state_name(status_.state),status_.missing.size());
        for(const auto &name:status_.missing)fprintf(stderr,"[diagnostic] missing=%s\n",name.c_str());
        show("Log salvo na raiz Documents: SSSS2iOS-*.log. Envie o arquivo mais recente.");
        break;''')])
    print("SSSS_DIAGNOSTICS_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
