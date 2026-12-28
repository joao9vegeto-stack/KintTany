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
// Two rolling session logs; never append to or truncate the previous crash log.
void ssss_ios_session_log() {
    @autoreleasepool {
        const std::string docs=documents_dir();
        if(docs.empty())return;
        std::error_code ec;
        fs::create_directories(docs,ec);
        if(ec)return;
        time_t now=time(nullptr);struct tm stamp{};gmtime_r(&now,&stamp);
        char date[32];strftime(date,sizeof date,"%Y%m%d-%H%M%S",&stamp);
        const std::string path=docs+"/log.txt",prev=docs+"/log.prev.txt";
        // POSIX rename replaces the previous log atomically on the same volume.
        // If rotation fails, do not truncate the existing log.
        if(fs::exists(path,ec)){
            if(::rename(path.c_str(),prev.c_str())!=0){perror("SSSS2iOS log rotate");return;}
        }else if(ec){fprintf(stderr,"[log] stat failed: %s\n",ec.message().c_str());return;}
        int fd=::open(path.c_str(),O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW,0600);
        if(fd<0){perror("SSSS2iOS log open");return;}
        fflush(stdout);fflush(stderr);
        if(dup2(fd,STDERR_FILENO)<0){close(fd);return;}
        if(dup2(fd,STDOUT_FILENO)<0)perror("stdout redirection");
        if(fd>2)close(fd);
        setvbuf(stdout,nullptr,_IONBF,0);setvbuf(stderr,nullptr,_IONBF,0);
        NSBundle *bundle=NSBundle.mainBundle;
        NSProcessInfo *proc=NSProcessInfo.processInfo;
        UIDevice *device=UIDevice.currentDevice;
        fprintf(stderr,"SSSS2iOS diagnostic session UTC=%s\nlog=%s\n",date,path.c_str());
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
    # The device IPS shows objc_msgSend(fileSystemRepresentation) in the
    # delayed picker/import path. Own scoped URLs by their copied paths and
    # never call a method on an unretained pointer held in a C++ vector.
    patch(k/"host/sdl/platform_ui_ios.mm",[
        ('''std::string documents_dir() {
    NSArray *paths =
        NSSearchPathForDirectoriesInDomains(NSDocumentDirectory, NSUserDomainMask, YES);
    return paths.count ? std::string([paths[0] fileSystemRepresentation]) : "";
}''',r'''std::string documents_dir() {
    static const std::string path=[]{
        @autoreleasepool {
            NSArray<NSString *> *paths=NSSearchPathForDirectoriesInDomains(
                NSDocumentDirectory,NSUserDomainMask,YES);
            NSString *value=paths.firstObject;
            const char *raw=value ? value.fileSystemRepresentation : nullptr;
            return raw ? std::string(raw) : std::string();
        }
    }();
    return path;
}'''),
        ('std::vector<NSURL *> g_scoped; // security-scoped URLs held for an import',
         'NSMutableDictionary<NSString *, NSURL *> *g_scoped; // owning, keyed by copied path'),
        ('''    std::vector<launcher::Picked> picked;
    for (NSURL *url in urls) {
        if (self.scoped && [url startAccessingSecurityScopedResource])
            g_scoped.push_back(url);
        launcher::Picked p;
        p.path = url.fileSystemRepresentation;
        p.name = url.lastPathComponent.UTF8String;
        picked.push_back(p);
    }
    if (self.done)
        self.done(picked, "");
    [g_delegates removeObject:self];''',r'''    __attribute__((objc_precise_lifetime)) RecompPickerDelegate *alive=self;
    (void)alive;
    std::vector<launcher::Picked> picked;
    for (NSURL *url in urls) {
        NSString *path=[url.path copy];
        const char *raw=path ? path.fileSystemRepresentation : nullptr;
        if(!raw || !*raw) {
            fprintf(stderr,"[picker] ignored URL without a filesystem path\n");
            continue;
        }
        launcher::Picked p;
        p.path=raw;
        NSString *key=[NSString stringWithUTF8String:p.path.c_str()];
        if(!key)continue;
        NSString *name=url.lastPathComponent;
        const char *displayName=name.UTF8String;
        p.name=displayName ? displayName : "Import";
        if(self.scoped && [url startAccessingSecurityScopedResource]) {
            if(!g_scoped)g_scoped=[NSMutableDictionary new];
            NSURL *previous=g_scoped[key];
            if(previous)[previous stopAccessingSecurityScopedResource];
            g_scoped[key]=url;
        }
        fprintf(stderr,"[picker] selected name=%s scoped=%d\n",p.name.c_str(),int(self.scoped));
        picked.push_back(std::move(p));
    }
    auto done=self.done;
    self.done=launcher::PickDone{};
    if(done)done(std::move(picked),"");
    [g_delegates removeObject:self];'''),
        ('''    if (self.done)
        self.done({}, "");
    [g_delegates removeObject:self];''',r'''    __attribute__((objc_precise_lifetime)) RecompPickerDelegate *alive=self;
    (void)alive;
    auto done=self.done;
    self.done=launcher::PickDone{};
    fprintf(stderr,"[picker] cancelled\n");
    if(done)done({},"");
    [g_delegates removeObject:self];'''),
        ('''        for (auto it = g_scoped.begin(); it != g_scoped.end(); ++it)
            if (p.path == (*it).fileSystemRepresentation) {
                [*it stopAccessingSecurityScopedResource];
                g_scoped.erase(it);
                return;
            }''',r'''        // Resolve by our own stable C++ path instead of messaging stale URLs.
        NSString *key=[NSString stringWithUTF8String:p.path.c_str()];
        if(!key || !g_scoped)return;
        NSURL *url=g_scoped[key];
        if(url){
            [url stopAccessingSecurityScopedResource];
            [g_scoped removeObjectForKey:key];
            fprintf(stderr,"[picker] released retained scoped URL\n");
        }'''),
        ('        fprintf(stderr,"documents=%s\\nexpected_game_folder=%s/game\\n",docs.c_str(),docs.c_str());',
         r'''        std::error_code game_ec;
        fs::create_directories(fs::path(docs)/"game",game_ec);
        fprintf(stderr,"documents=%s\nexpected_game_folder=%s/game\n",docs.c_str(),docs.c_str());
        fprintf(stderr,"[storage] direct game directory ready=%d error=%s\n",int(!game_ec),game_ec.message().c_str());''')
    ])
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
        show("Log salvo na raiz Documents: log.txt. Sessão anterior: log.prev.txt.");
        break;''')])
    print("SSSS_DIAGNOSTICS_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
