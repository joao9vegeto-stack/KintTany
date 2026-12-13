from __future__ import annotations
import argparse, hashlib, json, os, plistlib, re, shutil, struct, subprocess, sys, time, zipfile
from pathlib import Path

TITLE="0400A58024718000"
PIN="924c55ab992f435b337d79b06f4272b6b472cb35"
BUNDLE="Payload/DmIOS.app/"
BLOCK=16*1024*1024

def fail(msg):
    raise RuntimeError("[Requiem2iOS native relink] "+str(msg))

def cmd(argv,*,cwd=None,env=None,log=None):
    print("+", " ".join(map(str,argv)),flush=True)
    if log:
        with Path(log).open("a") as f:
            r=subprocess.run([str(x) for x in argv],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
        if r.returncode:
            tail=Path(log).read_text(errors="replace")[-5000:]
            fail(f"native build exit {r.returncode}; log: {log}\n{tail}")
    else:
        subprocess.run([str(x) for x in argv],cwd=cwd,env=env,check=True)

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for part in iter(lambda:f.read(BLOCK),b""):h.update(part)
    return h.hexdigest()

def extract_member(z,name,path,limit=None):
    info=z.getinfo(name)
    if limit and info.file_size>limit:fail("member too large: "+name)
    path.parent.mkdir(parents=True,exist_ok=True)
    with z.open(info) as inp,path.open("wb") as out:shutil.copyfileobj(inp,out,BLOCK)
    if path.stat().st_size!=info.file_size:fail("incomplete ZIP member: "+name)

def sections_macho(executable):
    """Read thin little-endian arm64 MH_EXECUTE LC_SEGMENT_64 section ranges."""
    secs={}
    with Path(executable).open("rb") as f:
        hdr=f.read(32)
        if len(hdr)!=32:fail("truncated Mach-O")
        magic,cpu,sub,filetype,ncmds,cmdbytes,flags,reserved=struct.unpack("<IiiIIIII",hdr)
        if magic!=0xfeedfacf or cpu!=0x0100000c or filetype!=2:
            fail(f"original binary is not thin arm64 executable ({magic:#x}, {cpu:#x}, {filetype})")
        fsize=Path(executable).stat().st_size
        end=32+cmdbytes
        if ncmds>1000 or cmdbytes>16*1024*1024 or end>fsize:fail("bad Mach-O commands")
        loc=32
        for _ in range(ncmds):
            f.seek(loc)
            desc=f.read(8)
            if len(desc)!=8:fail("truncated Mach-O command")
            command,size=struct.unpack("<II",desc)
            if size<8 or loc+size>end:fail("invalid Mach-O load command size")
            if command==0x19:
                block=desc+f.read(size-8)
                if len(block)<72:fail("truncated LC_SEGMENT_64")
                nsects=struct.unpack_from("<I",block,64)[0]
                if nsects>1000 or 72+80*nsects>len(block):fail("invalid Mach-O section table")
                for i in range(nsects):
                    sect=block[72+80*i:72+80*(i+1)]
                    name,segment,addr,nb,off,align=struct.unpack_from("<16s16sQQII",sect)
                    name=name.rstrip(b"\0").decode("ascii","replace")
                    segment=segment.rstrip(b"\0").decode("ascii","replace")
                    if not nb or off+nb>fsize:continue
                    if (segment,name) in secs:fail("duplicate Mach-O section: "+segment+","+name)
                    secs[(segment,name)]=(off,nb)
            loc+=size
    return secs

def section_sha256(executable, location):
    offset, size = location
    h=hashlib.sha256()
    with Path(executable).open("rb") as f:
        f.seek(offset)
        while size:
            part=f.read(min(size,BLOCK))
            if not part: fail("short section while verifying original guest code")
            h.update(part);size-=len(part)
    return h.hexdigest()

def assert_guest_pages_identical(original_binary,new_binary):
    old=sections_macho(original_binary)
    new=sections_macho(new_binary)
    checked={}
    for n in ("main","sdk"):
        keys=[("__TEXT",f"__dm{n}x0"),(f"__DM{n}W","__img"),("__TEXT",f"__dm{n}x1")]
        if ("__TEXT",f"__dm{n}x2") in old:keys.append(("__TEXT",f"__dm{n}x2"))
        for key in keys:
            if key not in old or key not in new:fail("guest segment disappeared: "+str(key))
            if old[key][1]!=new[key][1]:fail("guest section changed size: "+str(key))
            digest=section_sha256(original_binary,old[key])
            if section_sha256(new_binary,new[key])!=digest:
                fail("original guest ARM64 code/data changed during host relink: "+str(key))
            checked["/".join(key)]={"bytes":old[key][1],"sha256":digest}
    return checked

def extract_guest_sections(old_binary,ipa,z,patch_dir):
    fixups={}
    src_prefix=BUNDLE+"dm/"
    for n in ("main","sdk"):
        member=src_prefix+n+".fixups.tsv"
        if member not in z.namelist():fail("original IPA missing "+member)
        target=patch_dir/(n+".fixups.tsv")
        extract_member(z,member,target,16*1024*1024)
        fixups[n]={}
        for line in target.read_text(errors="replace").splitlines():
            if line.startswith("# ") and len(line.split())>=3:
                fields=line[2:].split(None,1)
                fixups[n][fields[0]]=fields[1].split()[0]
    secs=sections_macho(old_binary)
    manifest={}
    with Path(old_binary).open("rb") as f:
        for n in fixups:
            names=[("__TEXT",f"__dm{n}x0"),(f"__DM{n}W","__img"),("__TEXT",f"__dm{n}x1")]
            if ("__TEXT",f"__dm{n}x2") in secs:names.append(("__TEXT",f"__dm{n}x2"))
            if any(x not in secs for x in names):fail(f"missing original guest embedded sections for {n}: "+repr([x for x in names if x not in secs]))
            result=patch_dir/(n+".patched.bin")
            total=0; sizes=[]
            with result.open("wb") as out:
                for segment in names:
                    off,size=secs[segment]
                    f.seek(off)
                    left=size
                    while left:
                        part=f.read(min(left,BLOCK))
                        if not part:fail("short Mach-O section for "+n)
                        out.write(part);left-=len(part)
                    sizes.append(size);total+=size
            if total<0x4000 or total>1_500_000_000:fail("reconstructed guest module size suspicious: "+n)
            hdr=fixups[n]
            for req in ("TEXT_END","PATCH_OFF","KEY_PAGE_OFF","KEY_PAGE_SIZE"):
                if req not in hdr:fail("missing guest fixup header: "+n+" "+req)
            text_end=int(hdr["TEXT_END"],16)
            if sizes[0]!=(text_end+0x3fff)&~0x3fff:
                fail(f"rewritten module {n} text section differs from original fixups")
            if total%0x4000:fail("misaligned guest module "+n)
            manifest[n]={"total_bytes":total,"section_bytes":sizes,"sha256":sha256(result)}
    # Other original rewrite tables are used *unaltered* by the runtime.
    for info in z.infolist():
        if not info.filename.startswith(src_prefix) or info.is_dir():continue
        rel=info.filename[len(src_prefix):]
        if "/" in rel or not rel.endswith((".fixups.tsv",".gates.tsv",".cuts.tsv",".obs.tsv",".tsv")):continue
        target=patch_dir/rel
        if not target.exists():extract_member(z,info.filename,target,256*1024*1024)
    return manifest

def generate_and_build(engine,work,patch_dir,original_app_plist,original_binary):
    ios=engine/"dm/ios"
    gen=ios/"Gen"
    if gen.exists():shutil.rmtree(gen)
    gen.mkdir();(gen/"dm").mkdir()
    env=dict(os.environ)
    env.update(GAME=TITLE,DM_BUNDLE_ID="org.nxnative."+TITLE.lower(),
               DM_DISPLAY_NAME=str(original_app_plist.get("CFBundleDisplayName","Resident Evil Requiem")),
               DM_APP_VERSION=str(original_app_plist.get("CFBundleShortVersionString","1.0")),
               DM_APP_CATEGORY="public.app-category.action-games",DM_TEAM_ID="0000000000",
               DM_LANG=str(original_app_plist.get("DMLanguage","en-US")),DM_SHOW_FPS="YES",
               DM_SCHEME_NAME="DmIOS",GFXAPI="nvn")
    xconfig=subprocess.run([sys.executable,"tools/gen_build.py",engine/"dm/host",gen],
                            cwd=ios,env=env,capture_output=True,text=True)
    if xconfig.returncode:fail("native host generation failed: "+(xconfig.stdout+xconfig.stderr)[-4500:])
    embed=subprocess.run([sys.executable,"tools/gen_embed.py",patch_dir,gen/"embed.S","main","sdk"],
                         cwd=ios,env=env,capture_output=True,text=True)
    if embed.returncode:fail("embedded original guest pages failed: "+embed.stderr[-4500:])
    xconfig_text=xconfig.stdout
    if "HEADER_SEARCH_PATHS" not in xconfig_text or "DM_FRAMEWORKS" not in xconfig_text:
        fail("native host source/SDK generation is incomplete")
    outroot=(work/"XcodeDerived").resolve()
    xconfig_text+="\nOTHER_LDFLAGS = $(inherited) $(DM_FRAMEWORKS) -lz "+embed.stdout.strip()+"\n"
    xconfig_text+="DM_XCODE_OUTPUT_ROOT = "+str(outroot)+"\n"
    (gen/"dm.xcconfig").write_text(xconfig_text,encoding="utf-8")
    # Restore original tables and the exact launcher from original IPA in Gen/dm.
    for p in (work/"original_dm").rglob("*"):
        if p.is_file():
            dest=gen/"dm"/p.relative_to(work/"original_dm")
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,dest)
    (gen/"Assets.xcassets").mkdir()
    (gen/"Assets.xcassets"/"Contents.json").write_text('{"info":{"author":"xcode","version":1}}\n')
    (gen/"Info.plist").write_bytes(plistlib.dumps(original_app_plist))
    cmd(["xcodegen","generate","-q"],cwd=ios,env=env)
    logfile=(work/"native-xcodebuild.log").resolve()
    cmd(["xcodebuild","-project","DmIOS.xcodeproj","-scheme","DmIOS","-configuration","Release",
         "-destination","generic/platform=iOS","-derivedDataPath",outroot,
         "CODE_SIGNING_ALLOWED=NO","CODE_SIGNING_REQUIRED=NO","CODE_SIGN_IDENTITY=",
         "DM_COPY_GAME_RESOURCES=NO",f"DM_XCODE_OUTPUT_ROOT={outroot}",
         f"SYMROOT={outroot}/Build/Products",f"OBJROOT={outroot}/Build/Intermediates.noindex","build"],
        cwd=ios,env=env,log=logfile)
    product=outroot/"Build/Products/Release-iphoneos/DmIOS.app/DmIOS"
    if not product.is_file() or product.stat().st_size<10*1024*1024:fail("missing/empty native host build binary")
    sec=sections_macho(product)
    for n in ("main","sdk"):
        if ("__TEXT",f"__dm{n}x0") not in sec:fail("new binary lost original guest code: "+n)
    checked=assert_guest_pages_identical(original_binary,product)
    target=work/"DmIOS-relinked"
    shutil.copy2(product,target)
    target.chmod(target.stat().st_mode|0o111)
    return target,logfile,checked


from gpu_repack import table,raw_hash
from launcher_patch import apply as apply_launcher
ROOT=Path(__file__).resolve().parent
CHAIN="7752ec7001b4"
FIX="a5995bced9f7bd9a2b883d92c3e1f1c915cfeb6d"
KEYS=("ddbe985b7b252a16","9cbd1ee02dae9f36","a9e2acadae148742","0d9d7953d2910767","cc1baed32a8ed2e1","f0fccfe78c982eda")
SOURCE_RUN="49058640927"
SOURCE_SHA="cbee0ca8ba0e84880e230dd8c207959c5952ca0a"
SOURCE_IPA="c999a57b459fc27310c2a6e9aa6047f3f48376810070c48c601c0d2d98fca763"

def once(s,a,b):
    if s.count(a)!=1:fail("Exact source anchor mismatch: "+a[:100])
    return s.replace(a,b,1)

def patch_runtime(engine,identity):
    apply_launcher(engine)
    f=engine/"dm/gfx/nvn/nvn_mtl.m"
    s=f.read_text()
    patch=json.loads((ROOT/"storage_zero_backport.json").read_text())
    assert patch["commit"]==FIX and len(patch["hunks"])==8
    for a,b in patch["hunks"]:s=once(s,a,b)
    for a,b in json.loads((ROOT/"poll_isolation_patch.json").read_text()):s=once(s,a,b)
    # Report loose libraries actually opened, not just bundled in the IPA.
    anchor="    return lib_mark_file(lib_from_map((msl_map){.data = m, .size = len, .base = m, .base_len = len}, err), path);"
    s=once(s,anchor,"""    id<MTLLibrary> rq_lib = lib_mark_file(lib_from_map((msl_map){.data = m, .size = len, .base = m, .base_len = len}, err), path);
    if ([@[@"ddbe985b7b252a16_b.metallib", @"9cbd1ee02dae9f36_b.metallib", @"a9e2acadae148742_b.metallib", @"0d9d7953d2910767_b.metallib", @"cc1baed32a8ed2e1_b.metallib", @"f0fccfe78c982eda_b.metallib"] containsObject:path.lastPathComponent])
        MLOG("Requiem targeted loose library %s: %s (%zu bytes)", path.lastPathComponent.UTF8String, rq_lib ? "loaded" : "FAILED", len);
    return rq_lib;""")
    f.write_text(s)
    main=engine/"dm/ios/Sources/main.m"
    s=main.read_text()
    s=once(s,"static int boot_env(void) {","static int boot_env(void) {\n    fprintf(stderr, \"boot: "+identity+"; size-zero SBUFP backport a5995bced9f7\\n\");")
    main.write_text(s)
    launcher=engine/"dm/ios/Sources/Launcher.swift"
    s=launcher.read_text()
    a='                Text(filesReady ? "RomFS localizado" : "RomFS ausente ou incompatível")'
    s=once(s,a,'                Text("'+identity+'").font(.caption2).foregroundStyle(.secondary)\n'+a)
    launcher.write_text(s)
    menu=engine/"dm/ios/Sources/GameMenu.swift"
    m=menu.read_text()
    m=once(m,"    return items\n}","""    let quit = UIAction(title: "Sair do jogo", image: UIImage(systemName: "rectangle.portrait.and.arrow.right"), attributes: .destructive) { _ in requiem_request_quit() }
    items.append(UIMenu(options: .displayInline, children: [quit]))
    return items
}""")
    menu.write_text(m)
    bridge=engine/"dm/ios/Sources/DmIOS-Bridging-Header.h"
    bridge.write_text(bridge.read_text()+"\nvoid requiem_request_quit(void);\n")
    front=engine/"dm/ios/Sources/front_ios.m"
    front.write_text(front.read_text()+"""
// Use NXNative's existing graceful shutdown (not exit from a UI action).
void requiem_request_quit(void) {
    dispatch_async(dispatch_get_main_queue(), ^{
        static BOOL quitting = NO;
        if (quitting || !g_root.game || g_root.presentedViewController) return;
        UIAlertController *a = [UIAlertController alertControllerWithTitle:@"Sair do jogo"
            message:@"O progresso desde o ultimo save pode ser perdido. O cache de pipelines sera preservado."
            preferredStyle:UIAlertControllerStyleAlert];
        [a addAction:[UIAlertAction actionWithTitle:@"Cancelar" style:UIAlertActionStyleCancel handler:nil]];
        [a addAction:[UIAlertAction actionWithTitle:@"Sair" style:UIAlertActionStyleDestructive handler:^(UIAlertAction *action) {
            (void)action;
            if (quitting) return;
            quitting = YES;
            dm_gamepad_reset();
            fprintf(stderr, "Requiem: graceful shutdown requested from in-game menu\\n");
            dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
                dm_host_shutdown("Requiem: player requested quit");
            });
        }]];
        [g_root presentViewController:a animated:YES completion:nil];
    });
}
""")
    header=engine/"dm/gfx/nvn/dmsh_chain.h"
    if CHAIN not in header.read_text():fail("Pinned shader chain mismatch")
    print("Applied all eight upstream storage-buffer hunks, retained shader ABI, added build/override identity.",flush=True)


KEY="cc1baed32a8ed2e1"
WORKERS=16
SOURCE_HASH="459f93e6c9ccfd5591407bb83be175f8dbb1dbc99ea7d552643c948b6839cd29"
REF_HASH="e1d30869dd32a78013dd4ffa1d1683b72e92d88db49a202340452206bb65c579"

def worker_kernel(audit,stage,patchdir):
    patchdir.mkdir(parents=True,exist_ok=True)
    sources=list(audit.rglob(KEY+".mac.metal"))
    refs=list(audit.rglob(KEY+".ios.reflection.json"))
    assert len(sources)==len(refs)==1
    assert sha256(sources[0])==SOURCE_HASH and sha256(refs[0])==REF_HASH
    rf=json.loads(refs[0].read_text())
    assert rf["key"]==KEY+"_b" and rf["chain"]==CHAIN and rf["stage"]=="cs" and rf["threadgroup_size"]==[32,1,1]
    src=sources[0].read_text()
    # This persistent worker takes work from an atomic cursor, not its physical
    # group ID. Leave its work loop, counters, fences, ballot and guard intact.
    assert "threadgroup_position_in_grid" not in src and "threadgroups_per_grid" not in src
    assert "gl_WorkGroupID" not in src and "gl_GlobalInvocationID" not in src
    assert src.count("dm_loop_site 13: main0")==1
    pattern=r"atomic_fetch_or_explicit\((\(device atomic_uint\*\)&\(\*spvDescriptorSet0\.cp_s1\)\._m0\[_\d+ \? (512|513) : 0\]), 0u, memory_order_relaxed\)"
    matches=list(re.finditer(pattern,src))
    assert sorted(m.group(2) for m in matches)==["512","513"]
    patched,n=re.subn(pattern,lambda m:"atomic_load_explicit("+m.group(1)+", memory_order_relaxed)",src)
    assert n==2
    entry="kernel void main0(constant spvDescriptorSetBuffer0& spvDescriptorSet0 [[buffer(0)]], uint gl_SubgroupInvocationID [[thread_index_in_simdgroup]], device dm_loop_state& dm_loop [[buffer(28)]])\n{"
    replacement=entry[:-3]+", uint3 rq_group [[threadgroup_position_in_grid]], uint3 rq_grid [[threadgroups_per_grid]])\n{\n    // Limit identical queue consumers, not queued work. Uniform within each group.\n    ulong rq_linear = ulong(rq_group.x) + ulong(rq_grid.x) * (ulong(rq_group.y) + ulong(rq_grid.y) * ulong(rq_group.z));\n    if (rq_linear >= "+str(WORKERS)+"ul) return;"
    patched=once(patched,entry,replacement)
    for marker in ("atomic_fetch_add_explicit(","atomic_compare_exchange_weak_explicit(","atomic_thread_fence(","dm_lg_go(","dm_mwa_ballot("):
        assert patched.count(marker)==src.count(marker), marker
    msl=patchdir/(KEY+"_b.metal")
    msl.write_text(patched)
    air=patchdir/(KEY+".air")
    member=BUNDLE+"msl/b-"+CHAIN+"/"+KEY+"_b.metallib"
    lib=stage/member
    lib.parent.mkdir(parents=True,exist_ok=True)
    cmd(["xcrun","-sdk","iphoneos","metal","-c","-O1","-mios-version-min=18.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",msl,"-o",air])
    cmd(["xcrun","-sdk","iphoneos","metallib",air,"-o",lib])
    with lib.open("rb") as f:assert f.read(4)==b"MTLB"
    shutil.copyfile(lib,patchdir/lib.name)
    air.unlink()
    return member,{"sha256":sha256(lib),"source_sha256":sha256(msl),"original_source_sha256":SOURCE_HASH,"reflection_unchanged":True,"counter_poll_rmw_to_load":2,"max_persistent_worker_groups":WORKERS}

def main():
    if os.environ["GITHUB_REF"]!="refs/heads/Requiem2iOS":fail("Wrong branch")
    t=Path(os.environ["RUNNER_TEMP"])
    work=t/"requiem-relink";out=t/"requiem-output";engine=t/"requiem-engine"
    srcdir=t/"requiem-original";src=srcdir/"Requiem2iOS.ipa"
    for p in (work,out,engine,work/"original_dm",work/"original_rewritten"):p.mkdir(parents=True,exist_ok=True)
    old=json.loads((srcdir/"build-report.json").read_text())
    assert old["project"]=="Requiem2iOS" and old["title_id"]==TITLE and str(old["run_id"])==SOURCE_RUN and old["github_sha"]==SOURCE_SHA
    assert src.stat().st_size==int(old["ipa_size"]) and sha256(src)==old["ipa_sha256"]==SOURCE_IPA
    original=work/"original-DmIOS";patches=work/"original_rewritten";origdm=work/"original_dm"
    libname=BUNDLE+"msl/b-"+CHAIN+".img";exename=BUNDLE+"DmIOS"
    with zipfile.ZipFile(src) as z:
        entries=table(z)
        plist=plistlib.loads(z.read(BUNDLE+"Info.plist"))
        assert plist["DMTitleID"]==TITLE and plist["CFBundleExecutable"]=="DmIOS"
        assert libname in entries and not any(n.lower().endswith("/romfs.img") for n in entries)
        for key in KEYS:
            n=BUNDLE+"msl/b-"+CHAIN+"/"+key+"_b.metallib"
            assert hashlib.sha256(z.read(n)).hexdigest()==old["shader_overrides"][n]["sha256"]
        extract_member(z,exename,original,1_500_000_000)
        original.chmod(0o755)
        for i in z.infolist():
            if i.is_dir() or not i.filename.startswith(BUNDLE+"dm/"):continue
            rel=Path(i.filename[len(BUNDLE+"dm/"):])
            if rel.is_absolute() or ".." in rel.parts:fail("Unsafe member")
            extract_member(z,i.filename,origdm/rel,256*1024*1024)
        assert not (origdm/"nro.tsv").exists(), "NRO reconstruction not supported"
        guest=extract_guest_sections(original,src,z,patches)
        secs=sections_macho(original)
        if any("_nro_" in name or name.endswith("_jit") for _,name in secs):fail("Unexpected extra embedded code")
    cmd(["git","init","-q",engine])
    cmd(["git","-C",engine,"fetch","--depth","1","https://github.com/seedds/nxnative.git",PIN])
    cmd(["git","-C",engine,"checkout","--detach","FETCH_HEAD"])
    assert subprocess.check_output(["git","-C",engine,"rev-parse","HEAD"],text=True).strip()==PIN
    ident="Requiem2iOS Run #"+os.environ["GITHUB_RUN_NUMBER"]+" / "+os.environ["GITHUB_SHA"][:8]
    patch_runtime(engine,ident)
    profile=engine/"dm/games"/TITLE
    assert (profile/"game.tsv").is_file()
    for p in origdm.iterdir():
        if p.is_file() and p.name in ("shader_map.tsv","shader_pairs.tsv","pso_pairs.tsv","c1_full.tsv","cb_extent.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            shutil.copy2(p,profile/p.name)
    os.environ.update(DM_GAMES_DIR=str(profile.parent),DM_GAMES_FIRST="1",DM_GAME=TITLE,DM_LANG="pt-BR",IPHONEOS_DEPLOYMENT_TARGET="26.0")
    executable,buildlog,checked=generate_and_build(engine,work,patches,plist,original)
    assert CHAIN in (engine/"dm/gfx/nvn/dmsh_chain.h").read_text()
    ent=work/"entitlements.plist"
    e=subprocess.run(["codesign","-d","--entitlements",":-",str(original)],capture_output=True,check=True)
    if e.stdout.strip():
        ent.write_bytes(e.stdout);plistlib.loads(ent.read_bytes())
    else:fail("Original entitlement request missing")
    stage=work/"zip-stage";target=stage/exename;target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(executable,target);target.chmod(0o755)
    cmd(["codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,target])
    cmd(["codesign","--verify","--strict",target])
    checked=assert_guest_pages_identical(original,target)
    assert ident.encode() in target.read_bytes()
    dst=out/"Requiem2iOS.ipa";shutil.copyfile(src,dst)
    member,mod=worker_kernel(t/"requiem-audit",stage,t/"requiem-worker-patch")
    cmd(["zip","-q","-9","-X",str(dst.resolve()),exename],cwd=stage)
    cmd(["zip","-q","-0","-X","-D",str(dst.resolve()),member],cwd=stage)
    verified={}
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b,src.open("rb") as af,dst.open("rb") as bf:
        aa=table(a);bb=table(b)
        if set(bb)!=set(aa):fail("IPA member set changed unexpectedly")
        for n,i in aa.items():
            j=bb[n]
            if n in (exename,member):continue
            if (i.CRC,i.file_size,i.compress_size,i.compress_type,i.external_attr)!=(j.CRC,j.file_size,j.compress_size,j.compress_type,j.external_attr):fail("Original entry changed "+n)
            h=raw_hash(af,i)
            if h!=raw_hash(bf,j):fail("Original compressed bytes changed "+n)
            if n==libname or any(n.endswith(k+"_b.metallib") for k in KEYS):verified[n]=h
        assert hashlib.sha256(b.read(member)).hexdigest()==mod["sha256"]
        with b.open(exename) as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=sha256(target):fail("Packaged executable differs")
        bad=b.testzip()
        if bad:fail("ZIP CRC error "+bad)
    report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_size":dst.stat().st_size,"ipa_sha256":sha256(dst),"source_run_id":int(SOURCE_RUN),"source_commit":SOURCE_SHA,"source_ipa_sha256":SOURCE_IPA,"repack_revision":"persistent-worker-occupancy-v7","runtime_upstream_backport":FIX,"build_identity":ident,"guest_sections_verified":checked,"game_shaders_recompiled":1,"compiled_game_shaders":1,"shader_overrides":{**old["shader_overrides"],member:mod},"graceful_exit_menu":True,"unchanged_compressed_sha256":verified,"device_validation":False,"notes":"Measured cc1baed32a8ed2e1 accounts for about 90% of slow GPU intervals. Experimental occupancy cap of 16 identical persistent workers; no work-list or output cut intended, preserve all original queue operations and protections. No proof of queue progress or equivalent output on device yet."}
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
