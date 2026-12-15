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
            body=Path(log).read_text(errors="replace")
            errors="\n".join(line for line in body.splitlines() if re.search(r"\b(?:fatal )?error:|Undefined symbols|duplicate symbol|ld: ",line))
            tail=body[-5000:]
            fail(f"native build exit {r.returncode}; log: {log}\nCompiler diagnostics:\n{errors[:20000]}\n{tail}")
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
    xconfig_text+="\nOTHER_LDFLAGS = $(inherited) $(DM_FRAMEWORKS) -lz -Wl,-no_fixup_chains -Wl,-headerpad,0x4000 "+embed.stdout.strip()+"\n"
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
SOURCE_RUN="49203159796"
SOURCE_SHA="6dff22a562b16b06c7895747362de1ec28fd1501"
SOURCE_IPA="583d642d9297ae5930219e10e9bb7f7b4f9d5a77c71460bc31dd2485b2dd116b"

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
    for a,b in json.loads((ROOT/"memory_budget_patch.json").read_text()):s=once(s,a,b)
    for a,b in json.loads((ROOT/"va_metal_patch.json").read_text()):s=once(s,a,b)
    s=once(s,'const char *e = getenv("DM_NVN_CUT"); v = e ? atoi(e) : 256;','const char *e = getenv("DM_NVN_CUT"); v = e ? atoi(e) : 64;')
    s=once(s,'g_gp_min_ms = e ? atof(e) : 80;','g_gp_min_ms = e ? atof(e) : 25;')
    hle=engine/"dm/gfx/nvn/hle_nvn.c"
    c=hle.read_text()
    for a,b in json.loads((ROOT/"va_sparse_patch.json").read_text()):c=once(c,a,b)
    hle.write_text(c)
    # Report loose libraries actually opened, not just bundled in the IPA.
    anchor="    return lib_mark_file(lib_from_map((msl_map){.data = m, .size = len, .base = m, .base_len = len}, err), path);"
    s=once(s,anchor,"""    id<MTLLibrary> rq_lib = lib_mark_file(lib_from_map((msl_map){.data = m, .size = len, .base = m, .base_len = len}, err), path);
    if ([@[@"ddbe985b7b252a16_b.metallib", @"9cbd1ee02dae9f36_b.metallib", @"a9e2acadae148742_b.metallib", @"0d9d7953d2910767_b.metallib", @"cc1baed32a8ed2e1_b.metallib", @"f0fccfe78c982eda_b.metallib"] containsObject:path.lastPathComponent])
        MLOG("Requiem targeted loose library %s: %s (%zu bytes)", path.lastPathComponent.UTF8String, rq_lib ? "loaded" : "FAILED", len);
    return rq_lib;""")
    f.write_text(s)
    # Apply upstream production changes in original commit order; strict context validation.
    bp=json.loads((ROOT/"sparse_feedback_backports.json").read_text())
    assert sum(len(p["hunks"]) for p in bp)==37
    for p in bp:
        dest=engine/p["path"]; body=dest.read_text()
        for a,b in p["hunks"]:body=once(body,a,b)
        dest.write_text(body)
    body=f.read_text()
    perf=json.loads((ROOT/"render_perf_backport.json").read_text())
    assert perf["upstream"]=="816afaceaa44b152f5982b948c8e50d016cb782d"
    for a,b in perf["hunks"]:body=once(body,a,b)
    for a,b in json.loads((ROOT/"mdx_encoder_reuse.json").read_text()):body=once(body,a,b)
    f.write_text(body)
    bp=json.loads((ROOT/"requiem_vrange_backport.json").read_text())
    assert bp["upstream"]=="b57b457cfa563c1dc4ab0ad51521cfa5b3ea8718" and sum(len(x["hunks"]) for x in bp["files"])==25
    for part in bp["files"]:
        dest=engine/part["path"]; body=dest.read_text()
        for a,b in part["hunks"]:body=once(body,a,b)
        dest.write_text(body)
    body=f.read_text()
    for a,b in json.loads((ROOT/"hot_shader_attribution.json").read_text()):body=once(body,a,b)
    f.write_text(body)
    main=engine/"dm/ios/Sources/main.m"
    s=main.read_text()
    a="    front_hud_env();   // DM_METAL_HUD from the launch environment or an env file"
    s=once(s,a,"    fprintf(stderr, \"boot: "+identity+"; classic loader; sparse range cell index and independent vbuf generation; bounded GPU tessellation setup; hot shader attribution\\n\");\n"+a)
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



def validate_loader_binary(path):
    # Require real linker-generated classic dyld rebase/bind streams.
    # Never strip LC_DYLD_CHAINED_FIXUPS from an existing linked executable.
    with path.open("rb") as f:
        hdr=f.read(32)
        magic,cpu,sub,typ,ncmds,cmdbytes,flags,res=struct.unpack("<IiiIIIII",hdr)
        size=path.stat().st_size
        assert magic==0xfeedfacf and cpu==0x0100000c and typ==2
        assert ncmds<10000 and 32+cmdbytes<=size
        data=f.read(cmdbytes); pos=0; info=None; linkedit=None; first_text=None
        for i in range(ncmds):
            cmd,sz=struct.unpack_from("<II",data,pos)
            assert sz>=8 and pos+sz<=len(data)
            assert cmd!=0x80000034, "linker still emitted chained fixups"
            if cmd in (0x22,0x80000022):
                assert sz>=48 and info is None
                info=struct.unpack_from("<10I",data,pos+8)
            if cmd==0x19:
                name=data[pos+8:pos+24].rstrip(b"\0")
                if name==b"__LINKEDIT":linkedit=struct.unpack_from("<QQ",data,pos+40)
                if name==b"__TEXT":
                    n=struct.unpack_from("<I",data,pos+64)[0]
                    assert 72+80*n<=sz
                    for j in range(n):
                        section=pos+72+80*j
                        off=struct.unpack_from("<I",data,section+48)[0]
                        if off and (first_text is None or off<first_text):first_text=off
            pos+=sz
        assert pos==cmdbytes and info is not None and linkedit is not None
        assert first_text is not None and first_text-(32+cmdbytes)>=512
        assert info[1]>0 and (info[3]>0 or info[7]>0)
        for off,n in zip(info[::2],info[1::2]):
            if n:assert linkedit[0]<=off and off+n<=min(sum(linkedit),size)
        result={"chained_fixups":False,"classic_dyld_info":True,"rebase_bytes":info[1],"bind_bytes":info[3],"weak_bind_bytes":info[5],"lazy_bind_bytes":info[7],"header_free_bytes":first_text-(32+cmdbytes),"file_size":size}
        print(json.dumps(result,indent=2),flush=True)
        return result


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
    loader_report=validate_loader_binary(target)
    cmd(["zip","-q","-9","-X",str(dst.resolve()),exename],cwd=stage)
    verified={}
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b,src.open("rb") as af,dst.open("rb") as bf:
        aa=table(a);bb=table(b)
        if set(bb)!=set(aa):fail("IPA member set changed unexpectedly")
        for n,i in aa.items():
            j=bb[n]
            if n==exename:continue
            if (i.CRC,i.file_size,i.compress_size,i.compress_type,i.external_attr)!=(j.CRC,j.file_size,j.compress_size,j.compress_type,j.external_attr):fail("Original entry changed "+n)
            h=raw_hash(af,i)
            if h!=raw_hash(bf,j):fail("Original compressed bytes changed "+n)
            if n==libname or any(n.endswith(k+"_b.metallib") for k in KEYS):verified[n]=h
        with b.open(exename) as f:
            if hashlib.file_digest(f,"sha256").hexdigest()!=sha256(target):fail("Packaged executable differs")
        bad=b.testzip()
        if bad:fail("ZIP CRC error "+bad)
    report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_size":dst.stat().st_size,"ipa_sha256":sha256(dst),"source_run_id":int(SOURCE_RUN),"source_commit":SOURCE_SHA,"source_ipa_sha256":SOURCE_IPA,"repack_revision":"virtual-range-index-tess-hot-attribution-v16","virtual_range_tess_backport":"b57b457cfa563c1dc4ab0ad51521cfa5b3ea8718","hot_shader_attribution":True,"mdx_encoder_reuse_default":True,"alias_index_backport":"816afaceaa44b152f5982b948c8e50d016cb782d","graphics_backports":["0601395e5fb5b15f1227e903fc4e8330703d7e6e","2caf3fbbf2e854b8979dfcf431c1f5d4bd856a66","54fa3f886de7753a68f3084b7ecc4b71aaca6a5b"],"loader_validation":loader_report,"device_pso_archive_default":"off; bundle retained","default_segment_draws":64,"emergency_va_bytes":1073741824,"runtime_upstream_backport":FIX,"default_draw_barriers":"profile/full","default_anisotropy_floor":0,"small_cache_threshold_gib":9,"residency_trim_target_fraction":0.875,"default_gpuprof":"every:300","build_identity":ident,"guest_sections_verified":checked,"game_shaders_recompiled":0,"compiled_game_shaders":0,"shader_overrides":old["shader_overrides"],"graceful_exit_menu":True,"unchanged_compressed_sha256":verified,"device_validation":False,"notes":"Run 19 verified 15095 encoder merges but remains GPU bound, F3300 median GPU 37.55 ms and 25.1 fps. Backport upstream Requiem-specific virtual range index and vbuf generation decoupling plus bounded indexed tessellation setup. Exact contexts validated after Run19 changes. Attribute shader bind observations in sampled hot encoders; these are not individual shader timings. No quality cuts, no shader recompilation, no new guest code. Device validation required; sustained GPU improvement not established."}
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
