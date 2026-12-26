"""Re-link a verified NextGen artifact for the LiveContainer loader.
Never mutate chained fixup bytes. Reproduce the proven classic-linker build.
No shader compilation, no original NUP or RomFS download.
"""
import json,os,plistlib,shutil,struct,subprocess,sys,zipfile
from pathlib import Path
from perf_relink import (TITLE,BUNDLE,sha256,member_hash,zip_table,extract_member,
                         extract_guest_sections,sections_macho,assert_guest_pages_identical,
                         cmd,fail)
import nextgen as ng
from PIL import Image,ImageStat
T=Path(os.environ["RUNNER_TEMP"])
CHAIN=ng.CHAIN
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def audit(path,strict=False):
    size=path.stat().st_size
    with path.open("rb") as f:
        raw=f.read(32)
        magic,cpu,sub,typ,n,sz,flags,res=struct.unpack("<8I",raw)
        need(magic==0xfeedfacf and cpu==0x100000c and typ==2,"Not a thin ARM64 Mach-O executable")
        need(0<n<4096 and 0<sz<1<<20 and 32+sz<=size,"Invalid Mach-O load-command table")
        lc=f.read(sz);off=0;first=size;chains=[];dyld=[];sign=[]
        for _ in range(n):
            need(off+8<=sz,"Truncated load command")
            c,l=struct.unpack_from("<II",lc,off);need(l>=8 and l%4==0 and off+l<=sz,"Malformed load command")
            if c==0x19:
                need(l>=72,"Truncated segment")
                sects=struct.unpack_from("<I",lc,off+64)[0]
                need(72+80*sects<=l,"Truncated sections")
                for j in range(sects):
                    s=off+72+80*j
                    fl=struct.unpack_from("<I",lc,s+64)[0]&255
                    secsize=struct.unpack_from("<Q",lc,s+40)[0]
                    sec=struct.unpack_from("<I",lc,s+48)[0]
                    if sec and secsize and fl not in (1,12,18):
                        need(sec+secsize<=size,"File-backed section outside binary")
                        first=min(first,sec)
            elif c==0x80000034:
                need(l>=16,"Truncated chained-fixups command")
                at,count=struct.unpack_from("<II",lc,off+8)
                item={"offset":at,"size":count}
                if count>=28 and at+count<=size:
                    f.seek(at);v=struct.unpack("<7I",f.read(28))
                    item.update(version=v[0],imports_count=v[4],imports_format=v[5],symbols_format=v[6])
                chains.append(item)
            elif c in (0x22,0x80000022):
                need(l>=48,"Truncated dyld info")
                ranges=list(struct.unpack_from("<10I",lc,off+8))
                for at,count in zip(ranges[::2],ranges[1::2]):
                    need(not count or at+count<=size,"Classic dyld stream outside file")
                dyld.append(ranges)
            elif c==0x1d:
                need(l>=16,"Truncated signature command")
                at,count=struct.unpack_from("<II",lc,off+8)
                need(at+count<=size,"Signature outside binary")
                sign.append([at,count])
            off+=l
        need(off==sz,"Unexpected load command padding")
        report={"chained_fixups":chains,"classic_dyld_info":dyld,"load_command_slack":first-32-sz,"code_signatures":sign,"size":size}
        if strict:
            need(not chains,"LC_DYLD_CHAINED_FIXUPS present; refuse to publish")
            need(len(dyld)==1 and (dyld[0][3] or dyld[0][7]),"Classic bind stream missing")
            need(report["load_command_slack"]>=0x1000,"Insufficient load command space for container loader")
        return report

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
    ai=gen/"Assets.xcassets"/"AppIcon.appiconset";ai.mkdir()
    shutil.copy2(work/"icon.png",ai/"icon.png")
    (ai/"Contents.json").write_text(json.dumps({"images":[{"filename":"icon.png","idiom":"universal","platform":"ios","size":"1024x1024"}],"info":{"author":"xcode","version":1}}))
    with (gen/"dm.xcconfig").open("a") as f:f.write("\nDM_APPICON = AppIcon\n")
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
    return target,logfile,checked,product.parent


def main():
    need(os.environ["GITHUB_REF"]=="refs/heads/Prag2iOS","Wrong branch")
    source=T/"compat-source"; work=T/"compat-work";out=T/"compat-output"
    for p in (work,out,work/"original_dm",work/"original_rewritten"):p.mkdir(parents=True)
    old=json.loads((source/"build-report.json").read_text())
    run=int(os.environ["PRAG_COMPAT_SOURCE_RUN"])
    need(str(old["run_id"])==str(run) and old["shader_chain"]==CHAIN and old["engine_pin"]==ng.PIN,"Wrong source report")
    restored=run==52010254093
    need(restored==("restore" in old),"Mismatched restoration identity")
    ipas=list(source.glob("*.ipa"));need(len(ipas)==1,"Expected one verified source IPA")
    src=ipas[0];need(sha256(src)==old["ipa_sha256"],"Source SHA256 mismatch")
    stage=work/"stage";stage.mkdir();app=stage/BUNDLE
    original=work/"original-DmIOS";patches=work/"original_rewritten";origdm=work/"original_dm"
    exe=BUNDLE+"DmIOS";lib=BUNDLE+"msl/b-"+CHAIN+".img"
    with zipfile.ZipFile(src) as z:
        names=zip_table(z);info=plistlib.loads(z.read(BUNDLE+"Info.plist"))
        need(info["CFBundleExecutable"]=="DmIOS" and info["DMTitleID"]==TITLE and lib in names,"Wrong game/ABI")
        need(not any(n.lower().endswith("/romfs.img") for n in names),"Not a thin IPA")
        extract_member(z,exe,original,1_500_000_000);original.chmod(0o755)
        for i in z.infolist():
            if i.is_dir() or not i.filename.startswith(BUNDLE):continue
            rel=Path(i.filename)
            need(not rel.is_absolute() and ".." not in rel.parts,"Unsafe ZIP member")
            extract_member(z,i.filename,stage/rel)
            mode=(i.external_attr>>16)&0o777
            if mode:(stage/rel).chmod(mode)
            if i.filename.startswith(BUNDLE+"dm/"):
                extract_member(z,i.filename,origdm/i.filename[len(BUNDLE+"dm/"):],256*1024*1024)
        need(not (origdm/"nro.tsv").exists(),"Unexpected NRO reconstruction")
        guest=extract_guest_sections(original,src,z,patches)
        before=audit(original)
        print("[1/5] Original executable load commands:",json.dumps(before),flush=True)
    # Actual original artwork, already in the validated source repack.
    icon=app/"PragIcon.png"
    need(icon.is_file(),"Original game icon missing")
    with Image.open(icon) as im:
        im=im.convert("RGB")
        need(im.width==im.height and im.width>=128 and max(ImageStat.Stat(im).stddev)>10,"Blank or invalid game artwork")
        im.resize((1024,1024),Image.Resampling.LANCZOS).save(work/"icon.png")
    ng.checkout();ng.patch_host()
    if restored:
        from nextgen_restore_host import patch
        old["compat_host_transplants"]=patch(ng.ENGINE,old["restore"])
    profile=ng.ENGINE/"dm/games"/TITLE
    for p in origdm.iterdir():
        if p.is_file() and p.name in ("shader_map.tsv","shader_pairs.tsv","pso_pairs.tsv","c1_full.tsv","cb_extent.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            shutil.copy2(p,profile/p.name)
    os.environ.update(DM_GAMES_DIR=str(profile.parent),DM_GAMES_FIRST="1",DM_GAME=TITLE,DM_LANG="pt-BR",IPHONEOS_DEPLOYMENT_TARGET="26.0")
    # Original resources stay untouched; Xcode provides the native asset catalog
    # and icon metadata in addition to the explicit PNG files.
    info.pop("CFBundleIconName",None)
    for k in ("CFBundleIcons","CFBundleIcons~ipad","CFBundleIconFiles","CFBundleIconFile"):info.pop(k,None)
    print("[2/5] Re-link current engine with -no_fixup_chains and -headerpad,0x4000",flush=True)
    new,buildlog,checked,product=generate_and_build(ng.ENGINE,work,patches,info,original)
    after=audit(new,True)
    target=stage/exe;shutil.copy2(new,target);target.chmod(0o755)
    need((product/"Assets.car").is_file(),"Native Xcode icon catalog absent")
    shutil.copy2(product/"Assets.car",app/"Assets.car")
    generated=plistlib.loads((product/"Info.plist").read_bytes())
    finalinfo=plistlib.loads((app/"Info.plist").read_bytes())
    primary=generated.get("CFBundleIcons",{}).get("CFBundlePrimaryIcon",{})
    need(primary.get("CFBundleIconName")=="AppIcon" or primary.get("CFBundleIconFiles"),"actool did not generate primary icon metadata")
    for k in ("CFBundleIconName","CFBundleIcons","CFBundleIcons~ipad","CFBundleIconFiles","CFBundleIconFile"):
        if k in generated:finalinfo[k]=generated[k]
        else:finalinfo.pop(k,None)
    # Fallback for readers that use the legacy root icon array.
    finalinfo.setdefault("CFBundleIconFiles",["PragIcon60"])
    (app/"Info.plist").write_bytes(plistlib.dumps(finalinfo))
    changed={exe,BUNDLE+"Info.plist",BUNDLE+"Assets.car"}
    for p in product.glob("*.png"):
        if p.name.startswith("AppIcon"):
            shutil.copy2(p,app/p.name);changed.add(BUNDLE+p.name)
    print("[3/5] Native asset catalog and original artwork verified",flush=True)
    ent=work/"entitlements.plist"
    e=subprocess.run(["codesign","-d","--entitlements",":-",str(original)],capture_output=True,check=True)
    plistlib.loads(e.stdout);ent.write_bytes(e.stdout)
    cmd(["codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app])
    cmd(["codesign","--verify","--strict",app])
    signed=audit(target,True)
    checked=assert_guest_pages_identical(original,target)
    for p in (app/"_CodeSignature").rglob("*"):
        if p.is_file():changed.add(p.relative_to(stage).as_posix())
    print("[4/5] Signed Mach-O verified: no chained fixups; classic binding; padding",json.dumps(signed),flush=True)
    dst=out/("Prag2iOS-NextGen-LC-"+os.environ["GITHUB_SHA"][:8]+".ipa")
    shutil.copyfile(src,dst)
    cmd(["zip","-q","-6","-X",str(dst.resolve()),*sorted(changed)],cwd=stage)
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b:
        aa=zip_table(a);bb=zip_table(b)
        need(set(bb)==set(aa)|changed,"Unexpected ZIP changes")
        for n,i in aa.items():
            if n in changed or i.is_dir():continue
            j=bb[n];need((i.CRC,i.file_size,i.compress_size,i.compress_type)==(j.CRC,j.file_size,j.compress_size,j.compress_type),"Changed unrelated ZIP entry "+n)
            need(member_hash(a,n)==member_hash(b,n),"Changed unrelated resource "+n)
        for n in changed:need(member_hash(b,n)==sha256(stage/n),"Changed ZIP member SHA")
        need(b.testzip() is None,"IPA CRC failure")
        libhash=member_hash(b,lib);need(libhash==member_hash(a,lib)==old["shader_image_sha256"],"Shader image changed")
    report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"source_run_id":run,"source_ipa_sha256":old["ipa_sha256"],"ipa_sha256":sha256(dst),"ipa_size":dst.stat().st_size,"shader_recompile":False,"shader_image_sha256":libhash,"guest_sections":checked,"livecontainer_link_audit":{"before":before,"unsigned":after,"signed":signed},"native_icon_asset":True,"icon_sha256":sha256(icon),"restored_algorithms_preserved":restored,"device_validation":False,"fps60_verified":False}
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("[5/5] IPA verified; same shaders and guest pages; device test pending",flush=True)
if __name__=="__main__":main()
