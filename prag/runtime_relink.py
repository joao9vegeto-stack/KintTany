from __future__ import annotations
import argparse, hashlib, json, os, plistlib, re, shutil, struct, subprocess, sys, time, zipfile
from pathlib import Path

TITLE="0400C76024710000"
PIN="924c55ab992f435b337d79b06f4272b6b472cb35"
BUNDLE="Payload/DmIOS.app/"
BLOCK=16*1024*1024

def fail(msg):
    raise RuntimeError("[Prag2iOS native relink] "+str(msg))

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
               DM_DISPLAY_NAME=str(original_app_plist.get("CFBundleDisplayName","PRAGMATA")),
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



ROOT=Path(__file__).resolve().parent
CHAIN="7752ec7001b4"
SOURCE_RUN="49879854079"
SOURCE_SHA="b8c99e2607f2414a60508a6adf3c815451dddfd7"
ICON_URL="https://shared.fastly.steamstatic.com/community_assets/images/apps/3357650/9e2b5cfcd2dcc25531f84135a994d1365daf7369.ico"

def once(s,a,b):
    if s.count(a)!=1:fail("Exact source anchor mismatch: "+a[:100])
    return s.replace(a,b,1)

def patch_runtime(engine,ident):
    from launcher_patch import apply
    from hooklink_settings import apply as settings
    apply(engine);settings(engine)
    for part in json.loads((ROOT/"exit_menu_patch.json").read_text()):
        f=engine/part["path"]; body=f.read_text()
        for a,b in part["hunks"]:body=once(body,a,b)
        f.write_text(body)
    # Production backports with exact source anchors, applied in verified order.
    for part in json.loads((ROOT/"runtime_backports.json").read_text()):
        f=engine/part["path"]; body=f.read_text()
        for a,b in part["hunks"]:body=once(body,a,b)
        f.write_text(body)
    f=engine/"dm/gfx/nvn/nvn_mtl.m"
    body=f.read_text()
    a="        const uint64_t reserve = 2ull << 30;\n        int have_vm = map_bytes && arch_vm_room(&free_va, &largest);"
    b="        const uint64_t reserve = (TARGET_OS_IPHONE ? 5ull : 2ull) << 30;\n        int have_vm = map_bytes && arch_vm_room(&free_va, &largest);"
    body=once(body,a,b)
    f.write_text(body)
    launcher=engine/"dm/ios/Sources/Launcher.swift"
    s=launcher.read_text()
    s=once(s,'    private func appIcon() -> UIImage? {','    private func appIcon() -> UIImage? {\n        if let p = Bundle.main.path(forResource: "PragIcon", ofType: "png"), let i = UIImage(contentsOfFile: p) { return i }')
    launcher.write_text(s)
    main=engine/"dm/ios/Sources/main.m"
    s=main.read_text()
    a="    front_hud_env();   // DM_METAL_HUD from the launch environment or an env file"
    s=once(s,a,'    fprintf(stderr, "boot: '+ident+'; mesh stream 48; dec23 vertex-prefix and GPU-write range backports; pool-first VA; guest span bounds; Requiem range and alias indexes; ordered MDX reuse; direct two-pass instance walk; adaptive material discovery; coherent indirect dispatch; bidirectional sparse alias; station resource epochs; audited deferred alias fix; SDF residency-limited worker policy and active-mask repair; material fair scan and bounded prefetch; sampled hot shader attribution; material rebind; mesh failed snapshot retry; pass budget; game draw barriers; bounded material recovery; overlap lookup; complete material feedback and pressure-gated idle sweep; MDX intervening uniform write guard and generation retry; native mesh late-depth marking guard; full render and compute ordering; native mesh original-program dependencies (upstream issue 4035); native mesh argument pass recovery and original-program store tracking; c24 indirect GPU pointer discovery; selective mesh single writer and visibility probes; paired safe vertex math and native fragment derivatives; converged mesh winding barrier and mapped material reserve; physical alias snapshot validation and packed UV refresh; raw vertex and material flight recorder; integer visibility IDs; per-lane output tickets; strided section masks\\n");\n'+a)
    a='    dm_session_events_init(doc.fileSystemRepresentation, NULL, 1);   // before program_env so a missing variant or RomFS writes boot_failed'
    s=once(s,a,'    setenv("DM_EVENTS", "Prag2iOS-session.ndjson", 1);\n'+a)
    main.write_text(s)
    if CHAIN not in (engine/"dm/gfx/nvn/dmsh_chain.h").read_text():fail("Shader ABI mismatch")

def zip_table(z):
    a={}
    for i in z.infolist():
        if i.filename in a:fail("Duplicate ZIP member "+i.filename)
        a[i.filename]=i
    return a

def member_hash(z,n):
    with z.open(n) as f:return hashlib.file_digest(f,"sha256").hexdigest()

def add_icons(app,work):
    import urllib.request, io
    from PIL import Image
    urls=[ICON_URL,"https://shared.fastly.steamstatic.com/community_assets/images/apps/3357650/0d8b721b0f2f732184338c7831aa220c21e8a9da.tga"]
    last=None
    for url in urls:
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"})
            with urllib.request.urlopen(req,timeout=60) as r:data=r.read(16*1024*1024+1)
            if not 1024<=len(data)<=16*1024*1024:raise ValueError("invalid icon payload")
            with Image.open(io.BytesIO(data)) as src:
                if src.format=="ICO":
                    size=max(src.ico.sizes(),key=lambda a:a[0]*a[1])
                    art=src.ico.getimage(size).convert("RGBA")
                else:art=src.convert("RGBA")
            if art.width!=art.height or art.width<128:raise ValueError("not a square application icon")
            source=work/"prag-official-icon";source.write_bytes(data)
            print("Official application icon",url,art.size,flush=True)
            break
        except Exception as e:last=e
    else:
        # Do not publish a deceptive replacement if the actual square art is unavailable.
        fail("Official square icon unavailable: "+str(last))
    base=Image.new("RGBA",art.size,(12,18,28,255))
    base.alpha_composite(art)
    im=base.convert("RGB").resize((1024,1024),Image.Resampling.LANCZOS)
    im.save(app/"PragIcon.png")
    for size,name in [(120,"PragIcon60@2x.png"),(180,"PragIcon60@3x.png"),(152,"PragIcon76@2x.png"),(167,"PragIcon83.5@2x.png")]:
        im.resize((size,size),Image.Resampling.LANCZOS).save(app/name)
    p=app/"Info.plist";info=plistlib.loads(p.read_bytes())
    info.pop("CFBundleIconName",None)
    info["CFBundleIcons"]={"CFBundlePrimaryIcon":{"CFBundleIconFiles":["PragIcon60"],"UIPrerenderedIcon":True}}
    info["CFBundleIcons~ipad"]={"CFBundlePrimaryIcon":{"CFBundleIconFiles":["PragIcon60","PragIcon76","PragIcon83.5"],"UIPrerenderedIcon":True}}
    info["CFBundleIconFiles"]=["PragIcon60"]
    p.write_bytes(plistlib.dumps(info))
    return sha256(source)

def main():
    if os.environ["GITHUB_REF"]!="refs/heads/Prag2iOS":fail("Wrong branch")
    t=Path(os.environ["RUNNER_TEMP"])
    work=t/"prag-relink";out=t/"prag-output";engine=t/"prag-engine";srcdir=t/"prag-original"
    src=srcdir/"Prag2iOS-b8c99e26-run28.ipa"
    for p in (work,out,engine,work/"original_dm",work/"original_rewritten"):p.mkdir(parents=True,exist_ok=True)
    old=json.loads((srcdir/"build-report.json").read_text())
    if old["project"]!="Prag2iOS" or old["title_id"]!=TITLE or str(old["run_id"])!=SOURCE_RUN or old["github_sha"]!=SOURCE_SHA:fail("Wrong source report")
    if old["ipa_sha256"]!="b99e54448336bfa7fc444652349df245991f517be6882194a7fc93af416982b8" or src.stat().st_size!=int(old["ipa_size"]) or sha256(src)!=old["ipa_sha256"]:fail("Verified Run 28 IPA digest mismatch")
    original=work/"original-DmIOS";patches=work/"original_rewritten";origdm=work/"original_dm"
    libname=BUNDLE+"msl/b-"+CHAIN+".img";exename=BUNDLE+"DmIOS"
    stage=work/"zip-stage";stage.mkdir()
    app=stage/BUNDLE
    with zipfile.ZipFile(src) as z:
        entries=zip_table(z)
        plist=plistlib.loads(z.read(BUNDLE+"Info.plist"))
        if plist["DMTitleID"]!=TITLE or plist["CFBundleExecutable"]!="DmIOS":fail("Wrong original game")
        if libname not in entries or any(n.lower().endswith("/romfs.img") for n in entries):fail("Invalid thin IPA")
        extract_member(z,exename,original,1_500_000_000);original.chmod(0o755)
        for i in z.infolist():
            if i.is_dir() or not i.filename.startswith(BUNDLE+"dm/"):continue
            rel=Path(i.filename[len(BUNDLE+"dm/"):])
            if rel.is_absolute() or ".." in rel.parts:fail("Unsafe member")
            extract_member(z,i.filename,origdm/rel,256*1024*1024)
        if (origdm/"nro.tsv").exists():fail("NRO reconstruction unsupported")
        guest=extract_guest_sections(original,src,z,patches)
        # Stage the original app to regenerate the resource signature after icon changes.
        for i in z.infolist():
            if i.is_dir() or not i.filename.startswith(BUNDLE):continue
            rel=Path(i.filename)
            if rel.is_absolute() or ".." in rel.parts:fail("Unsafe IPA member")
            dest=stage/rel
            mode=(i.external_attr>>16)&0xffff
            if mode & 0o170000 == 0o120000:fail("Unexpected symlink in IPA")
            extract_member(z,i.filename,dest)
            if mode & 0o777:dest.chmod(mode&0o777)
    cmd(["git","init","-q",engine])
    cmd(["git","-C",engine,"fetch","--depth","1","https://github.com/seedds/nxnative.git",PIN])
    cmd(["git","-C",engine,"checkout","--detach","FETCH_HEAD"])
    if subprocess.check_output(["git","-C",engine,"rev-parse","HEAD"],text=True).strip()!=PIN:fail("Engine mismatch")
    ident="Prag2iOS Run #"+os.environ["GITHUB_RUN_NUMBER"]+" / "+os.environ["GITHUB_SHA"][:8]
    patch_runtime(engine,ident)
    from prag_visibility import patch_native, compile_selected
    patch_native(engine,once)
    import dec23_backports, test_dec23
    dec23_backports.apply(engine,once)
    test_dec23.run(engine/"dm/gfx/nvn/nvn_mtl.m")
    import test_mesh_stream
    test_mesh_stream.run(engine/"dm/gfx/nvn/nvn_mtl.m")
    selected=compile_selected(engine,t/"prag-batch-audit",work,app)
    profile=engine/"dm/games"/TITLE
    for p in origdm.iterdir():
        if p.is_file() and p.name in ("shader_map.tsv","shader_pairs.tsv","pso_pairs.tsv","c1_full.tsv","cb_extent.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            shutil.copy2(p,profile/p.name)
    os.environ.update(DM_GAMES_DIR=str(profile.parent),DM_GAMES_FIRST="1",DM_GAME=TITLE,DM_LANG="pt-BR",IPHONEOS_DEPLOYMENT_TARGET="26.0")
    executable,buildlog,checked=generate_and_build(engine,work,patches,plist,original)
    target=stage/exename;shutil.copy2(executable,target);target.chmod(0o755)
    checked=assert_guest_pages_identical(original,target)
    if ident.encode() not in target.read_bytes():fail("Missing build identity")
    # Verify all five prior loose overrides before replacing the two visibility queues.
    icon_hash=old["icon_source_sha256"]
    overrides=old["shader_overrides"]
    expected={"msl/b-"+CHAIN+"/"+key+"_b.metallib" for key in ("251426e9d44fd558","12a52b683eec95c1","9cbd1ee02dae9f36","8c48c7ffd257c63d","a39d5e8748386dea")}
    if set(overrides)!=expected:fail("Run 11 missing corrected shaders")
    for rel,meta in overrides.items():
        if sha256(app/rel)!=meta["sha256"]:fail("Run 11 shader identity mismatch "+rel)
    from paired_shading import KEYS
    from visibility_id import ALPHA,OPAQUE,MATERIAL_Z
    prefix="msl/b-"+CHAIN+"/"
    for name in (ALPHA,OPAQUE,MATERIAL_Z):
        base=selected[prefix+name+"_b.metallib"]
        side=selected[prefix+name+"_bx.metallib"]
        if not side["typed_side"] or side["sha256"]!=base["sha256"]:fail("Visibility side mismatch "+name)
    if prefix+MATERIAL_Z+"_b.metallib" not in selected:fail("Missing material depth shader")
    from instance_clip import KEY as CAMERA
    if not selected.get(prefix+CAMERA+"_b.metallib",{}).get("instance_front"):fail("Missing instance pass")
    if len(selected)!=16+len(KEYS) or set(overrides)&set(selected):fail("Incomplete paired shader overrides")
    if not {"msl/b-"+CHAIN+"/"+k+"_b.metallib" for k in KEYS} <= set(selected):fail("Missing paired override")
    from prag_hiz import compile_queues
    queues=compile_queues(t/"prag-batch-audit",work,app,overrides)
    if len(queues)!=2 or not set(queues)<=set(overrides):fail("Visibility queue override mismatch")
    selected.update(queues)
    overrides={**overrides,**selected}
    ent=work/"entitlements.plist"
    e=subprocess.run(["codesign","-d","--entitlements",":-",str(original)],capture_output=True,check=True)
    if not e.stdout.strip():fail("Original entitlement request missing")
    ent.write_bytes(e.stdout);plistlib.loads(ent.read_bytes())
    cmd(["codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app])
    cmd(["codesign","--verify","--strict",app])
    checked=assert_guest_pages_identical(original,target)
    dst=out/("Prag2iOS-"+os.environ["GITHUB_SHA"][:8]+"-run"+os.environ["GITHUB_RUN_NUMBER"]+".ipa")
    shutil.copyfile(src,dst)
    changed=[exename]+[BUNDLE+n for n in selected]
    if (app/"_CodeSignature/CodeResources").exists():changed.append(BUNDLE+"_CodeSignature/CodeResources")
    cmd(["zip","-q","-9","-X",str(dst.resolve()),*changed],cwd=stage)
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b:
        aa=zip_table(a);bb=zip_table(b)
        if set(bb)!=set(aa)|set(changed):fail("Unexpected IPA member change")
        for n,i in aa.items():
            if n in changed or i.is_dir():continue
            j=bb[n]
            if (i.CRC,i.file_size,i.compress_size,i.compress_type,i.external_attr)!=(j.CRC,j.file_size,j.compress_size,j.compress_type,j.external_attr):fail("Original member changed "+n)
            if member_hash(a,n)!=member_hash(b,n):fail("Original bytes changed "+n)
        if member_hash(b,exename)!=sha256(target):fail("Executable mismatch")
        for n,meta in overrides.items():
            if member_hash(b,BUNDLE+n)!=meta["sha256"]:fail("Targeted shader mismatch "+n)
        if b.testzip() is not None:fail("ZIP integrity failure")
        libhash=member_hash(b,libname)
    report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_size":dst.stat().st_size,"ipa_sha256":sha256(dst),"source_run_id":int(SOURCE_RUN),"source_commit":SOURCE_SHA,"source_ipa_sha256":old["ipa_sha256"],"repack_revision":"prag-dec23-vertex-write-ranges-1","dec23_host_regression":True,"dec23_upstream_refs":["92e8db3f7a8f7481e45a1b33ef9e2eaad5e53cb1","57c74120b574435c036fbc1386d39e587e88d05e"],"gpu_write_wide_cutoff_pages":64,"vertex_mapped_prefix":True,"device_flicker_validated":False,"sparse_union_coverage":True,"mesh_directory_feedback":True,"lod_count_validation":True,"instance_front":True,"instance_source_audit_run":50249166351,"homogeneous_bounds":True,"direct_instance_passes":2,"depth_comparison_probe":True,"conservative_hiz_scans":0,"scalar_output_sites":13,"typed_sides":3,"explicit_visibility_id":True,"vertex_material_capture":True,"physical_alias_snapshot_guard":True,"uv_endpoint_shaders":2,"mesh_winding_barrier":True,"mapped_material_reserve_mib":256,"depth_pair_audit_run":49974216419,"safe_vertex_math":True,"native_gradient_sites":sum(x.get("native_gradients",0) for x in selected.values()),"guest_sections_verified":checked,"shader_image_sha256":libhash,"game_shaders_recompiled":len(selected)-3,"compiled_game_shaders":len(selected)-3,"targeted_libraries":len(selected),"visibility_trace":True,"range_validated_mdx":True,"host_mesh_snapshot":True,"guest_virtual_span_bounds":True,"mdx_write_epoch_validation":"guest_indirect_barrier","pool_marks_every_frame":False,"optional_submission_segmentation_default":True,"mdx_encoder_reuse":True,"cut_draws_default":128,"pass_split_draws_default":512,"requiem_common_host_pin":"4b1ddeba86a9b58cc1847fcdec8db00617552b51","sdf_site10_poll_fix":True,"sparse_read_retry":True,"mesh_indirect_record_overlap_fix":True,"shader_overrides":overrides,"device_validation":False,"va_reserve_gib":5,"runtime_backport_hunks":252,"native_mesh_full_program_hazards":True,"native_mesh_binding_retry":True,"c24_pointer_discovery":True,"native_mesh_original_program_store_tracking":True,"forensic_audit_run":49944749245,"full_render_order_default":True,"full_dispatch_order_default":True,"mesh_late_depth_mark_guard":True,"mdx_intervening_uniform_guard":True,"mdx_mesh_single_lookup":True,"mdx_sparse_generation_retry":True,"material_feedback_before_budget":True,"material_unavailable_retry":True,"material_family_retry":True,"idle_sweep_headroom_mib":1024,"idle_sweep_allocation_percent":78,"guest_draw_barriers_default":False,"material_failed_retry_window":8,"adaptive_idle_cache":True,"overlap_lookup_fix":True,"material_registration_requeue":True,"mesh_failed_snapshot_retry":True,"sparse_retry_on_mapping":True,"hot_shader_attribution":True,"material_prefetch_cap_mib":2048,"material_scan_fairness":True,"sdf_workers_default":4,"sdf_workers_adaptive_after_cap":[2,1],"sdf_targeted_kk3":True,"sdf_noinline_poll":True,"audited_bidirectional_deferred_update_fix":True,"station_sdf_cap_trace":True,"queue_override_archive_bypass":True,"station_mesh_fresh_pso":True,"sparse_specialization_guard":True,"mdx_sparse_epoch":True,"args_dirty_at_commit":True,"bidirectional_sparse_alias_order":True,"indirect_compute_grid_snapshot":True,"encoder_end_alias_default":True,"loop_cap_repeat_telemetry":120,"persistent_poll_isolation":True,"persistent_queue_count":1,"targeted_culling_isolation":True,"known_ssbo_hazard_ordering":True,"unknown_alias_ordering_default":True,"loop_isolation_min_sites":8,"dynamic_storage_conflict_recheck":True,"gmem_prediction_relearn":True,"streaming_mark_hold_frames":5,"texture_probe_interval_frames":10,"gpu_profile_every":121,"gpu_profile_threshold_ms":25,"queue_workers_default":16,"queue_worker_limit_exact_grid":[128,1,1],"queue_poll_acquire":False,"queue_poll_relaxed_read_only":True,"native_quit_menu":True,"emergency_va_bytes_max":8589934592,"emergency_va_slots_max":8,"va_arena_host_floor_gib":2,"shader_whole_image_ios":False,"session_events_default":"Prag2iOS-session.ndjson","session_events_truncate":True,"invalidate_mapped_range_sync":True,"gmem_prediction_default":False,"queue_sync_upstream":"15674581387b2e9de9e1fed0924e5bda08c6c97c","icon_source":ICON_URL,"icon_source_sha256":icon_hash,"build_identity":ident}
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
