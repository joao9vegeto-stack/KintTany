#!/usr/bin/env python3
"""FH (Route C) native-only relink, based on HookLink2iOS's host-only pipeline.
Reconstruct original rewritten modules from the recovered Mach-O; never invoke
patch_nso, shader_split, dmsh_build, build_ipa_from_nsp or offline PSO.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from symbolicate_ios_crash import parse_macho_sections

TITLE="040074A01BF12000"
CHAIN="89f44f9b6bb0"
ORIGINAL="0be01bbada5dd7f8d1d4e090a4fb1b805010b4294a8c961e618c81737b7726a3"
PIN="c78d7375bea9c862679ec294a6a69ff3e22e18d0"
MODULES=("main","sdk")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def cmd(args, cwd, env=None, log=None):
    print("+"," ".join(map(str,args)),flush=True)
    args=list(map(str,args))
    if log:
        with log.open("w") as f:
            p=subprocess.run(args,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
        if p.returncode:
            print(log.read_text(errors="replace")[-24000:],flush=True)
            p.check_returncode()
    else:
        subprocess.run(args,cwd=cwd,env=env,check=True)

def guest_parts(path):
    _,_,sections=parse_macho_sections(path)
    parts={}
    with path.open("rb") as f:
        for module in MODULES:
            keys=[("__TEXT",f"__dm{module}x0"),(f"__DM{module}W","__img"),("__TEXT",f"__dm{module}x1")]
            extra=("__TEXT",f"__dm{module}x2")
            if extra in sections: keys.append(extra)
            chunks=[]
            for key in keys:
                sec=sections[key]
                if not sec["size"] or sec["size"]%0x4000: raise ValueError("invalid guest section "+str(key))
                f.seek(sec["file_offset"])
                data=f.read(sec["size"])
                if len(data)!=sec["size"]: raise ValueError("truncated guest section "+str(key))
                chunks.append(data)
            parts[module]=chunks
    return parts

def guest_hashes(parts):
    return {m:[{"size":len(x),"sha256":sha(x)} for x in xs] for m,xs in parts.items()}

def replace(path,old,new,report,label):
    s=path.read_text()
    if s.count(old)!=1: raise ValueError(f"missing/duplicate native anchor {label}: {path}")
    after=s.replace(old,new,1)
    path.write_text(after)
    report.append({"change":label,"file":str(path),"before":sha(s.encode()),"after":sha(after.encode())})

# Profile changes occur before the guest SDK reads GetInfo/SetHeapSize.
# The returned span must actually have been reserved; never report fake pool capacity.
RESERVE_CODE=r'''
#if TARGET_OS_IPHONE
// Bananza: the original Switch 2 profile uses a 9 GiB application pool.
// An iPhone may reject a single large reservation. Try contiguous adjacent
// 1 GiB Mach allocations without VM_FLAGS_OVERWRITE. Each successful chunk is
// exclusively owned and protected before it is used; release the exact prefix
// on failure. No fixed mmap onto an unrelated mapping, no entitlement bypass.
extern int dm_kleo_set_memory(uint64_t reserve, uint64_t pool);
static uint8_t *kleo_reserve_segmented(size_t size) {
    const size_t unit = (size_t)1 << 30;
    // First use the normal allocator if the OS allows a single reservation.
    void *normal = mmap(NULL,size,PROT_NONE,MAP_PRIVATE|MAP_ANON,-1,0);
    if (normal != MAP_FAILED) return normal;
    // Restrict search to a bounded, aligned range within Switch-compatible VA.
    for (uint64_t base=0x100000000ull; base+size<=0x1000000000ull; base+=0x10000000ull) {
        size_t done=0;
        while (done<size) {
            size_t n=size-done<unit?size-done:unit;
            vm_address_t at=(vm_address_t)(base+done);
            kern_return_t kr=vm_allocate(mach_task_self(),&at,n,VM_FLAGS_FIXED);
            if (kr!=KERN_SUCCESS) break;
            if (at!=base+done || vm_protect(mach_task_self(),at,n,FALSE,VM_PROT_NONE)!=KERN_SUCCESS) {
                vm_deallocate(mach_task_self(),at,n);
                break;
            }
            done+=n;
        }
        if (done==size) return (uint8_t *)(uintptr_t)base;
        if (done) vm_deallocate(mach_task_self(),(vm_address_t)base,done);
    }
    return MAP_FAILED;
}
static int kleo_try_larger_pool(const char *alias_override) {
    const char *mode=getenv("DM_KLEO_MEMORY_MODE"), *file=getenv("DM_GUEST_FILE");
    const int explicit_file=file && *file && atoi(file)>0;
    if (strcmp(dm_profile()->id,"040074A01BF12000") ||
        (mode && !strcmp(mode,"6g")) || (alias_override && *alias_override) ||
        (file && *file && atoi(file)<=0)) return 0;
    if (dm_profile()->mem_alias!=0x10000000ull || dm_profile()->mem_stack!=0x10000000ull ||
        dm_profile()->mem_reserve!=0x180000000ull || dm_profile()->app_pool!=0x150000000ull) {
        LOG("Kleo2iOS: custom profile; keep requested memory layout");
        return 0;
    }
    const char *dir=getenv("DM_GUEST_FILE_DIR");
    char tmp[1024]; struct statfs fs;
    if (!dir || !*dir) {
        if (!confstr(_CS_DARWIN_USER_TEMP_DIR,tmp,sizeof tmp)) return 0;
        dir=tmp;
    }
    // Use actual free space, not a fabricated pool. The HookLink watcher tracks dirty pages.
    if (statfs(dir,&fs)) { LOG("DK2iOS: cannot read backing volume, errno %d",errno); return 0; }
    uint64_t disk=(uint64_t)fs.f_bavail*fs.f_bsize;
    LOG("DK2iOS: backing volume %.2f GiB free, iOS memory room %.2f GiB",
        disk/1073741824.0,os_proc_available_memory()/1073741824.0);
    // Sparse backing consumes blocks only when dirty pages are written. Match
    // HookLink admission: the watchdog checks actual available blocks and
    // dirty unbacked pages, rather than insisting that all virtual bytes fit.
    // Retain the 3 GiB guard and at least 1 GiB of startup write headroom.
    const char *mf=getenv("DM_GUEST_FILE_MIN_FREE");
    uint64_t guard=mf && *mf ? env_size("DM_GUEST_FILE_MIN_FREE",0,0x100000) : 3ull<<30;
    if (guard < (3ull<<30)) guard=3ull<<30;
    if (disk < guard+(1ull<<30)) {
        LOG("DK2iOS: sparse backing admission refused: %.2f GiB free, %.2f GiB required for startup and guard",disk/1073741824.0,(guard+(1ull<<30))/1073741824.0);
        return 0;
    }
    // Match the actual guard to admission. Never lower a user's higher limit.
    if (mf && *mf && env_size("DM_GUEST_FILE_MIN_FREE",0,0x100000)<guard)
        setenv("DM_GUEST_FILE_MIN_FREE","3G",1);
    // Include intermediate real pools: a 6 GiB single-mmap cap does not
    // prove a 6.25 or 6.5 GiB segmented reservation is impossible.
    static const unsigned candidates_mib[]={9216,8192,7680,7168,6656,6400,6144,5888,5632};
    for (size_t i=0;i<sizeof(candidates_mib)/sizeof(candidates_mib[0]);i++) {
        size_t pool=(size_t)candidates_mib[i]<<20, reserve=pool+0x30000000ull;
        LOG("DK2iOS: trying %u MiB app pool (%.2f GiB virtual reservation; sparse backing)",candidates_mib[i],reserve/1073741824.0);
        uint8_t *p=kleo_reserve_segmented(reserve);
        if (p==MAP_FAILED) { LOG("DK2iOS: %u MiB pool reservation refused by iOS",candidates_mib[i]); continue; }
        // The host still needs address space for Metal, malloc and threads.
        // A small independent VA probe is not a physical RAM allocation.
        void *host_probe=mmap(NULL,512ull<<20,PROT_NONE,MAP_PRIVATE|MAP_ANON,-1,0);
        if (host_probe==MAP_FAILED) {
            munmap(p,reserve);
            LOG("DK2iOS: %u MiB pool leaves insufficient host VA headroom",candidates_mib[i]);
            continue;
        }
        munmap(host_probe,512ull<<20);
        if (!dm_kleo_set_memory(reserve,pool)) { munmap(p,reserve); continue; }
        g_as=p; g_reserve=reserve;
        setenv("DM_GUEST_FILE","1",1);
        guest_file_init();
        if (g_gf_n) {
            LOG("DK2iOS: effective %u MiB app pool, %.2f GiB reserved, file-backed",candidates_mib[i],reserve/1073741824.0);
            return 1;
        }
        munmap(g_as,g_reserve);
        g_as=NULL;
        dm_kleo_set_memory(0x180000000ull,0x150000000ull);
        LOG("DK2iOS: %u MiB pool backing refused; rolled back, trying smaller pool",candidates_mib[i]);
    }
    if (explicit_file) setenv("DM_GUEST_FILE","1",1); else unsetenv("DM_GUEST_FILE");
    LOG("[RED] DK2iOS: all larger real VA reservations/backings failed; fallback 5.25 GiB may fail VoxelSceneHeap. See individual reservation results.");
    return 0;
}
#endif
'''

def patch_host(engine):
    report=[]
    p=engine/"dm/host/hle_profile.c"
    replace(p,"void dm_profile_log(void) {",r'''// Called exclusively at guest memory initialization, before the SDK starts.
int dm_kleo_set_memory(uint64_t reserve, uint64_t pool) {
    if (strcmp(dm_profile()->id,"040074A01BF12000") ||
        reserve!=pool+0x30000000ull || pool<0x150000000ull || pool>0x240000000ull) return 0;
    P.mem_reserve=reserve; P.app_pool=pool;
    return 1;
}
void dm_profile_log(void) {''',report,"Bananza effective memory profile")
    p=engine/"dm/host/hle_svc.c"
    # Full coherent file-backed memory subsystem from the pinned HookLink runtime.
    source_patch=json.loads((Path(__file__).resolve().parent/"dk2ios_hooklink_memory.json").read_text())
    if source_patch["upstream"]!="ee3ce6a02bc737d38795f0a96cce494cee7a799c": raise ValueError("wrong HookLink source")
    for entry in source_patch["pairs"]:
        replace(p,entry["old"],entry["new"],report,entry["label"])
    replace(p,"static void mem_init_once(void) {",RESERVE_CODE+"\nstatic void mem_init_once(void) {",report,"segmented reservation without overwriting foreign VM ranges")
    # If file mapping fails after partially replacing the owned reservation,
    # restore it in chunks: a single >6 GiB fixed mmap may be refused.
    old='    if (mmap(g_as, g_reserve, PROT_NONE, MAP_PRIVATE | MAP_ANON | MAP_FIXED, -1, 0) != g_as) die("reserve guest AS again after DM_GUEST_FILE (errno %d)", errno);'
    new=r'''    for (size_t off=0;off<g_reserve;) {
        size_t len=g_reserve-off; if (len>((size_t)1<<30)) len=(size_t)1<<30;
        uint8_t *at=g_as+off;
        if (mmap(at,len,PROT_NONE,MAP_PRIVATE|MAP_ANON|MAP_FIXED,-1,0)!=at)
            die("restore owned guest AS chunk after DM_GUEST_FILE (errno %d)",errno);
        off+=len;
    }'''
    replace(p,old,new,report,"chunked restoration of owned file-backed mappings")
    old='    g_as = mmap(NULL, g_reserve, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);\n    if (g_as == MAP_FAILED) die("reserve guest AS");\n    guest_file_init();'
    new=r'''#if TARGET_OS_IPHONE
    int larger=kleo_try_larger_pool(as);
    if (!larger) {
#endif
        g_as = mmap(NULL, g_reserve, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (g_as == MAP_FAILED) die("reserve guest AS");
        guest_file_init();
#if TARGET_OS_IPHONE
    }
    LOG("DK2iOS FH native recovery v6: reserve %#llx pool %#llx backing %s",
        (unsigned long long)g_reserve,(unsigned long long)dm_profile()->app_pool,g_gf_n?"file":"anonymous");
#endif'''
    # g_reserve must return to the original 6 GiB after a failed backing attempt.
    new=new.replace("if (!larger) {","if (!larger) {\n        g_reserve = RESERVE - dm_profile()->mem_alias + alias;")
    replace(p,old,new,report,"select larger real pool before guest SDK initialization")
    # Explicitly report the actual heap request and result before scene startup.
    replace(p,'if (size > g_heap_cap) { LOG("SetHeapSize OOM: req %#zx > cap %#zx", size, g_heap_cap);',
            'LOG("DK2iOS SetHeapSize request %#zx cap %#zx pool %#llx",size,g_heap_cap,(unsigned long long)dm_profile()->app_pool);\n        if (size > g_heap_cap) { LOG("SetHeapSize OOM: req %#zx > cap %#zx", size, g_heap_cap);',report,"heap request diagnostics")
    # Backport HookLink NXNative's real graphics-tier service. The game itself
    # allocates its framebuffer and chooses dynamic resolution; no shader ABI
    # change, no present-only resize, no edits to game instructions.
    oe=engine/"dm/host/hle_oe.c"
    replace(oe,'HLE_FORCE("_ZN2nn2oe23GetCurrentGraphicsScaleEv", "graphics scale (Switch 2, through am): 0 handheld, 1 console", int, h_oe_GfxScale, void) { return opmode() == 1; }',r'''HLE_FORCE("_ZN2nn2oe23GetCurrentGraphicsScaleEv", "graphics scale (Switch 2, through am): DK2iOS native quality tier", int, h_oe_GfxScale, void) {
    const char *e = getenv("DM_GFX_SCALE");
    int tier = 2;
    if (e && e[0] >= '0' && e[0] <= '2' && !e[1]) tier = e[0] - '0';
    static _Atomic int logged = -1;
    if (atomic_exchange(&logged,tier) != tier)
        LOG("DK2iOS graphics tier %d (native framebuffer scale %s; console mode %d)",tier,tier==0?"1.0":tier==1?"0.8":"2/3",opmode());
    return tier;
}''',report,"HookLink GetCurrentGraphicsScale backport: native framebuffer tiers 0/1/2")
    # HookLink X1 table reuse, bounded to 32 rather than 64 given Bananza's pressure.
    metal=engine/"dm/gfx/nvn/nvn_mtl.m"
    # Keep the actual 60 Hz display-link clock while the game requests
    # interval 1/2/3 (60/30/20). Avoid the 60<->30 Hz link reconfiguration
    # on each temporary even interval. Do not override the game simulation.
    replace(metal,"static int link_30hz(void) { return !front_fullscreen() || front_screen_variable_refresh(); }",r'''static int link_30hz(void) {
    static int allow = -1;
    if (allow < 0) {
        const char *e = getenv("DM_DK2IOS_LINK30");
        allow = e && !strcmp(e,"1");
        MLOG("DK2iOS display link: %s; original game intervals preserved",allow?"adaptive 60/30 Hz":"stable 60 Hz clock");
    }
    return allow && (!front_fullscreen() || front_screen_variable_refresh());
}''',report,"stable 60 Hz link without overriding game interval; opt-in legacy mode")
    replace(metal,"enum { POOL_SPARES = 16 };","enum { POOL_SPARES = 32 }; // Kleo: conservative HookLink table reuse",report,"HookLink texture-table reuse, 32 spare buffers")
    # X3 read-only admission on old Metal archive implementation, no Zelda-specific shaders.
    replace(metal,"static void pso4_init(void) {",r'''static int kleo_archive_room(NSString *dir, uint64_t minimum) {
#if TARGET_OS_IPHONE
    if (!dir) return 0;
    NSDictionary *info=[NSFileManager.defaultManager attributesOfFileSystemForPath:dir.stringByDeletingLastPathComponent error:nil];
    uint64_t freeBytes=[info[NSFileSystemFreeSize] unsignedLongLongValue];
    return freeBytes>=minimum && NSProcessInfo.processInfo.thermalState<NSProcessInfoThermalStateSerious;
#else
    return 1;
#endif
}
static void pso4_init(void) {''',report,"HookLink storage/thermal archive admission helper")
    replace(metal,"        NSMutableArray<id<MTL4Archive>> *arch = [NSMutableArray array], *archp = [NSMutableArray array];",r'''        int kleo_capture_ok=kleo_archive_room(g_arch_dir,16ull<<30);
        if (g_arch_dir && !kleo_capture_ok) MLOG("Kleo2iOS: PSO archives read-only (storage/thermal headroom)");
        NSMutableArray<id<MTL4Archive>> *arch = [NSMutableArray array], *archp = [NSMutableArray array];''',report,"read existing caches, suppress new archive capture under pressure")
    replace(metal,"if (runf.count > PSO_ARCH_COMPACT && arch_compact_allowed())","if (kleo_capture_ok && runf.count > PSO_ARCH_COMPACT && arch_compact_allowed())",report,"disable compaction when memory/disk headroom is tight")
    replace(metal,"        else if (g_arch_dir) {\n            g_ep = ep_new();","        else if (g_arch_dir && kleo_capture_ok) {\n            g_ep = ep_new();",report,"do not capture a second pipeline archive under pressure")
    # Existing archive write path is already serialized. Abandon only the new
    # period, accounting its captures exactly; never delete existing archives.
    replace(metal,"    if (!n) return;\n    [NSFileManager.defaultManager createDirectoryAtPath:g_arch_dir",r'''    if (!n) return;
    if (!kleo_archive_room(g_arch_dir,12ull<<30)) {
        atomic_store(&g_arch_cap_off,1);
        if (ep->compacting) g_compact_bad=1;
        atomic_fetch_sub(&g_arch_new,n); atomic_fetch_sub(&g_arch_new_vd,vd);
        MLOG("Kleo2iOS: pipeline archive write deferred; guest backing disk reserve preserved");
        return;
    }
    [NSFileManager.defaultManager createDirectoryAtPath:g_arch_dir''',report,"HookLink pre-write storage and thermal guard")
    perf=json.loads((Path(__file__).resolve().parent/"dk2ios_mesh_readonly.json").read_text())
    if perf["upstream"]!="ee3ce6a02bc737d38795f0a96cce494cee7a799c" or perf["base"]!=PIN: raise ValueError("wrong geometry backport source")
    for entry in perf["pairs"]:
        replace(engine/entry["path"],entry["old"],entry["new"],report,entry["label"])
    perf10=json.loads((Path(__file__).resolve().parent/"dk2ios_allocator_v10.json").read_text())
    if perf10["base"]!=PIN or perf10["upstream"]!="ee3ce6a02bc737d38795f0a96cce494cee7a799c": raise ValueError("wrong allocator backport source")
    for entry in perf10["pairs"]:
        replace(engine/entry["path"],entry["old"],entry["new"],report,entry["label"])
    return report

def relink(framework,nx,out,manifest):
    engine=nx/"engine"; ios=engine/"dm/ios"; gen=ios/"Gen"
    if (nx/".upstream-ref").read_text().strip()!=PIN: raise ValueError("wrong engine pin")
    header=engine/"dm/gfx/nvn/dmsh_chain.h"
    lock=engine/"dm/gfx/tools/dmsh_chain.lock"
    hdr=header.read_bytes(); locked=lock.read_bytes()
    if CHAIN.encode() not in hdr: raise ValueError("original shader ABI missing")
    if manifest["loader"]!="FH" or manifest["modules"]!=list(MODULES) or manifest.get("nro_count")!=0: raise ValueError("unexpected framework layout")
    exe=framework/manifest["framework_executable"]
    if file_sha(exe)!=ORIGINAL: raise ValueError("not the audited recovered framework")
    original=guest_parts(exe); expected=guest_hashes(original)
    work=out/"native-work"; work.mkdir()
    patches=work/"rewritten"; patches.mkdir()
    for module,chunks in original.items():
        shutil.copy2(framework/"dm"/(module+".fixups.tsv"),patches/(module+".fixups.tsv"))
        with (patches/(module+".patched.bin")).open("wb") as f:
            for data in chunks: f.write(data)
    # Preserve exactly the game's instruction at the verified crash site.
    if original["main"][0][0x401138:0x40113c]!=bytes.fromhex("800240f9") or original["main"][0][0x40115c:0x401160]!=bytes.fromhex("081138b8"):
        raise ValueError("recovered crash site differs from historical disassembly")
    changes=patch_host(engine)
    if header.read_bytes()!=hdr or lock.read_bytes()!=locked: raise ValueError("shader ABI changed")
    if gen.exists(): shutil.rmtree(gen)
    gen.mkdir(); (gen/"dm").mkdir(); (gen/"framework").mkdir()
    (gen/"Assets.xcassets").mkdir()
    (gen/"Assets.xcassets/Contents.json").write_text('{"info":{"author":"xcode","version":1}}')
    shutil.copytree(framework/"dm",gen/"framework/dm")
    for name in ("profile.tsv","game.manifest.json"): shutil.copy2(framework/name,gen/"framework"/name)
    env=dict(os.environ,GAME=TITLE,GFXAPI="nvn",DM_DISPLAY_NAME="Donkey Kong Bananza",
             DM_APP_VERSION="1.0",DM_APP_CATEGORY="public.app-category.action-games",
             DM_BUNDLE_ID="org.nxnative.shell",DM_TEAM_ID="0000000000",
             DM_LANG="pt-BR",DM_SHOW_FPS="YES",DM_SCHEME_NAME="DmIOS",
             DM_COPY_ROMFS="NO",DM_PSO_GPUS="none")
    # gen_build compiles only internal host Metal kernels and expands make's host sources.
    cfg=subprocess.check_output([sys.executable,str(ios/"tools/gen_build.py"),str(engine/"dm/host"),str(gen)],cwd=ios,env=env,text=True)
    flags=subprocess.check_output([sys.executable,str(ios/"tools/gen_embed.py"),str(patches),str(gen/"embed.S"),*MODULES],cwd=ios,env=env,text=True)
    (gen/"dm.xcconfig").write_text(cfg+"\nOTHER_LDFLAGS = $(inherited) $(DM_FRAMEWORKS) "+flags.strip()+"\n")
    (gen/"framework.xcconfig").write_text("OTHER_LDFLAGS = $(inherited) "+flags.strip()+"\n")
    cmd(["xcodegen","generate","-q","--spec","project-framework.yml"],ios,env)
    dd=work/"dd"
    name=framework.stem
    cmd(["xcodebuild","-project","DmIOS.xcodeproj","-target","DmShellGame",
         "-configuration","Release","-sdk","iphoneos","CODE_SIGNING_ALLOWED=NO",
         "CODE_SIGNING_REQUIRED=NO","CODE_SIGN_IDENTITY=",f"PRODUCT_NAME={name}",
         "PRODUCT_BUNDLE_IDENTIFIER=org.nxnative.shell.game",
         f"DM_XCODE_OUTPUT_ROOT={dd}",f"SYMROOT={dd}/Build/Products",
         f"OBJROOT={dd}/Build/Intermediates.noindex","build"],ios,env,out/"native-xcodebuild.log")
    product=dd/"Build/Products/Release-iphoneos"/framework.name/exe.name
    if not product.is_file(): raise ValueError("native FH build did not produce framework executable")
    after=guest_hashes(guest_parts(product))
    if after!=expected: raise ValueError("native relink changed original guest code/data")
    if header.read_bytes()!=hdr or lock.read_bytes()!=locked: raise ValueError("shader chain changed while building")
    native_sha=file_sha(product)
    if native_sha==ORIGINAL: raise ValueError("native framework was not rebuilt")
    shutil.copy2(product,exe); exe.chmod(0o755)
    report=dict(engine_pin=PIN,shader_chain=CHAIN,changes=changes,guest_sections=after,
                source_framework_sha256=ORIGINAL,new_framework_sha256=native_sha,
                game_code_rewritten=False,game_shaders_recompiled=False,
                memory_recovery="adaptive 9 to 5.5 GiB real sparse-backed pool, 3 GiB storage target, refreshed pressure decisions with hard safety floors, 512 MiB host VA probe; fallback 5.25 GiB",
                hooklink_memory_source="ee3ce6a02bc737d38795f0a96cce494cee7a799c",
                graphics_recovery="native tier 2 default (0/1/2 selectable), stable display-link clock (adaptive optional), original game intervals and shaders preserved",
                requires_device_validation=True)
    (out/"native-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("KLEO_NATIVE_RELINK_OK",json.dumps(report),flush=True)
    return report
