"""Prag2iOS new engine generation. Old handoff is input provenance only.
Linux: verified original ExeFS/RomFS/DLC -> freshly rewritten modules and shader package.
Mac: new-chain Metal CAS only, four disjoint shards, checked merge and thin IPA.
No legacy shader override or host binary is copied across an incompatible ABI.
"""
import hashlib,json,os,re,shutil,subprocess,sys,tarfile,time,zipfile
from pathlib import Path
import mac_build as legacy
from drive_chunks import download_drive_file
from mac_shards import export_shard,merge_shards
from mac_parallel import compile_with_budget

ROOT=Path(__file__).resolve().parent
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
CHAIN="17dcc21b8f59"
OLD="7752ec7001b4"
C={**legacy.C,"engine_pin":PIN,"patch_id":"prag-nextgen-17dcc21b8f59-v1"}
BASE=json.loads((ROOT/"handoff.json").read_text())
REQ=json.loads((ROOT/"nextgen-request.json").read_text())
T=Path(os.environ.get("RUNNER_TEMP","/tmp")).resolve()
ENGINE=T/"prag-engine"
WORK=T/"prag-work"
OUT=T/"prag-output"
INPUT=T/"prag-nextgen-input"
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def progress(n,msg):
    print(f"[Prag2iOS NEXTGEN {n}] {msg}",flush=True)
def digest(p):return legacy.digest(p)
def run(*cmd):subprocess.run(list(map(str,cmd)),check=True)
def checkout():
    require(REQ["engine_pin"]==PIN and REQ["shader_chain"]==CHAIN,"Migration identity mismatch")
    require(BASE["title_id"]==C["title_id"] and BASE["package_version"]==C["package_version"],"Wrong game")
    require(BASE["source_sha256"]==REQ["source_sha256"],"Unverified original source")
    run("git","init",ENGINE)
    run("git","-C",ENGINE,"fetch","--depth","1",C["engine_repo"],PIN)
    run("git","-C",ENGINE,"checkout","--detach","FETCH_HEAD")
    require(subprocess.check_output(["git","-C",str(ENGINE),"rev-parse","HEAD"],text=True).strip()==PIN,"Wrong engine")
    require(f'#define DMSH_CHAIN "{CHAIN}"' in (ENGINE/"dm/gfx/nvn/dmsh_chain.h").read_text(),"Wrong shader ABI")
    p=(ENGINE/"dm/games"/C["title_id"]/"game.tsv").read_text()
    require("package\t"+C["package_version"] in p and all(x in p for x in C["build_ids"].values()),"Wrong profile/module IDs")
    require("mem_alias\t0x118000000" in p and "mem_reserve\t0x140000000" in p,"Missing new iOS virtual-memory profile")
    native=(ENGINE/"dm/gfx/nvn/nvn_mtl.m").read_text()
    require("vrange_covers" in native and "dm_sb_fits" in native and "g_res_want" in native,"Expected upstream optimizations absent")
    progress("1/6","Engine, profile and shader chain verified: "+PIN+" / "+CHAIN)
def drive():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    c=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive","v3",credentials=c,cache_discovery=False),c
def once(s,a,b):
    require(s.count(a)==1,"Source anchor mismatch: "+a[:100])
    return s.replace(a,b,1)
def patch_host():
    from launcher_patch import apply
    apply(ENGINE)
    # Use the same link mode as the device-tested legacy repacks.
    shell=ENGINE/"dm/ios/tools/build_ipa.sh"
    ss=shell.read_text()
    a='echo "OTHER_LDFLAGS = \$(inherited) \$(DM_FRAMEWORKS) $F" >> Gen/dm.xcconfig'
    b='echo "OTHER_LDFLAGS = \$(inherited) \$(DM_FRAMEWORKS) -Wl,-no_fixup_chains -Wl,-headerpad,0x4000 $F" >> Gen/dm.xcconfig'
    shell.write_text(once(ss,a,b))
    # Upstream now supplies a proper exit request with save flushing.
    game_menu=ENGINE/"dm/ios/Sources/GameMenu.swift"
    require("front_ios_quit()" in game_menu.read_text(),"Upstream graceful exit missing")
    swift=ENGINE/"dm/ios/Sources/Launcher.swift"
    s=swift.read_text()
    s=once(s,'    private func appIcon() -> UIImage? {','    private func appIcon() -> UIImage? {\n        if let p = Bundle.main.path(forResource: "PragIcon", ofType: "png"), let i = UIImage(contentsOfFile: p) { return i }')
    # Only expose switches verified to exist in this engine; do not carry the
    # old local DRS/scale/perf67 settings into a new engine ABI.
    rows=[
      {"env":"DM_HL_PAD_SWAP","kind":"choice","label":"Controle: inverter botões","note":"Controles físicos.","default":"0","section":"Controls","options":[["0","Original"],["1","A/B"],["2","X/Y"],["3","A/B e X/Y"]]},
      {"env":"DM_FRAMEGEN_SCALE","kind":"choice","label":"FrameGen: escala","note":"100% preserva a resolução dos quadros reais. FrameGen é opcional.","default":"1","section":"Graphics","needs":"DM_FRAMEGEN=1","options":[["1","100% — qualidade"],["0.85","85%"],["0.75","75%"]]},
      {"env":"DM_NVN_SB_FITS","kind":"toggle","label":"Buffers: especialização por binding","note":"Otimização oficial de shaders; desative para comparação.","default":"1","section":"Performance","level":"advanced"},
      {"env":"DM_NVN_MTLQ2","kind":"toggle","label":"Metal 4: fila compute independente","note":"Fila assíncrona quando o jogo permite. Desative para comparação.","default":"1","section":"Performance","level":"advanced"},
      {"env":"DM_PRESENT_LINK","kind":"choice","label":"Apresentação","note":"Não altera a taxa de simulação.","default":"1","section":"Game","options":[["0","Direta"],["1","60 Hz"],["2","120 Hz"]]}
    ]
    data=json.dumps({"settings":rows},ensure_ascii=False,separators=(",",":"))
    s=once(s,"    let model = LauncherModel(file.settings)",'    let pragRows = Data(#"'+data+'"#.utf8)\n    var settings = file.settings\n    if let extra = try? JSONDecoder().decode(SettingsFile.self, from: pragRows) {\n        for row in extra.settings where !settings.contains(where: { $0.env == row.env }) { settings.append(row) }\n    }\n    let model = LauncherModel(settings)')
    swift.write_text(s)
    pad=ENGINE/"dm/ios/Sources/DmGamepad.m";s=pad.read_text()
    a='    const char *e = getenv("DM_PAD_MERGE"); g_merge = e && atoi(e);'
    s=once(s,a,r'''    const char *swap = getenv("DM_HL_PAD_SWAP");
    if (swap && *swap) {
        if (!strcmp(swap, "1")) pad_map_parse(&g_padmap, "A=B,B=A");
        else if (!strcmp(swap, "2")) pad_map_parse(&g_padmap, "X=Y,Y=X");
        else if (!strcmp(swap, "3")) pad_map_parse(&g_padmap, "A=B,B=A,X=Y,Y=X");
    }
'''+a)
    pad.write_text(s)
    settings=ENGINE/"dm/games/settings.tsv"
    defaults={"DM_FRAMEGEN":"0","DM_PRESENT_UPSCALE":"off","DM_HDR":"0","DM_DISPLAY_RES":"720","DM_OPMODE":"1","DM_PSO_PREBUILD":"0","DM_PSO_MTL4":"1"}
    lines=[]
    for line in settings.read_text().splitlines():
        a=line.split("\t")
        if a[0] in defaults:
            require(len(a)>=4,"Settings schema changed")
            a[3]=defaults[a[0]];line="\t".join(a)
        lines.append(line)
    settings.write_text("\n".join(lines)+"\n")
    p=ENGINE/"dm/ios/Sources/LauncherSettings.swift";s=p.read_text()
    a="        for s in settings {\n            if fixed.contains(s.env), let v = env[s.env] {"
    b=r'''        // First launch on a different shader ABI: reset only obsolete graphics defaults.
        if !ignoreSaved && !defaults.bool(forKey: "prag.nextgen.17dcc21b8f59") {
            for key in ["DM_FRAMEGEN","DM_FRAMEGEN_SCALE","DM_HDR","DM_PRESENT_UPSCALE","DM_DISPLAY_RES","DM_OPMODE","DM_PSO_PREBUILD","DM_PRESENT_LINK"] where !fixed.contains(key) {
                defaults.removeObject(forKey: "launcher." + key)
            }
            defaults.set(true, forKey: "prag.nextgen.17dcc21b8f59")
        }
'''+a
    p.write_text(once(s,a,b))
    # Never load old cached PSO binaries or an old per-device pipeline manifest.
    p=ENGINE/"dm/gfx/nvn/nvn_mtl.m";s=p.read_text()
    for filename in ("pso_user.tsv","pso_archive","pso_manifest.tsv.gz"):
        if filename=="pso_manifest.tsv.gz":
            a='return save && *save ? [[@(save) stringByDeletingLastPathComponent] stringByAppendingPathComponent:@"pso_manifest.tsv.gz"] : nil;'
            b=a.replace("pso_manifest.tsv.gz","pso_manifest-"+CHAIN+".tsv.gz")
        else:
            a='stringByAppendingPathComponent:@"'+filename+'"]'
            new=("pso_user-"+CHAIN+".tsv") if filename=="pso_user.tsv" else ("pso_archive-"+CHAIN)
            b=a.replace(filename,new)
        s=once(s,a,b)
    p.write_text(s)
    p=ENGINE/"dm/ios/Sources/main.m";s=p.read_text()
    a="    front_hud_env();   // DM_METAL_HUD from the launch environment or an env file"
    s=once(s,a,'    fprintf(stderr, "boot: Prag2iOS NEXTGEN Run '+os.environ.get("GITHUB_RUN_NUMBER","local")+' / '+os.environ.get("GITHUB_SHA","local")[:8]+'; shader ABI '+CHAIN+'; upstream #4035 + FC223; fresh Metal libraries\\n");\n'+a)
    a="    dm_session_events_init(doc.fileSystemRepresentation, NULL, 1);   // before program_env so a missing variant or RomFS writes boot_failed"
    s=once(s,a,'    setenv("DM_EVENTS", "Prag2iOS-session.ndjson", 1);\n'+a)
    p.write_text(s)
    progress("2/6","Launcher, save-safe quit, controls and isolated pipeline cache verified")
def prepare():
    checkout()
    api,cred=drive()
    # Restore the original extracted game files from the authenticated
    # handoff. No dependency on a retained NUP or any old compiled shader.
    require(shutil.disk_usage(T).free>int(BASE["work"]["size"])*2+int(BASE["romfs"]["size"])+12*2**30,"Insufficient Linux storage")
    WORK.mkdir()
    def restore(key,dest):
        item=BASE[key]
        actual=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute()
        require(not actual.get("trashed") and C["drive_folder_id"] in actual.get("parents",[]) and int(actual["size"])==int(item["size"]),"Wrong verified Drive asset: "+key)
        download_drive_file(api,{**actual,**item},dest,credentials=cred)
        require(digest(dest)==item["sha256"],"SHA256 mismatch: "+key)
    progress("2/6","Restore verified original ExeFS and DLC from Linux handoff")
    original=T/"prag-original-work.tar"
    restore("work",original)
    with tarfile.open(original) as tar:
        prior=json.load(tar.extractfile("linux-stage.json"))
        for k in ("title_id","package_version","engine_pin","patch_id","source_sha256","shader_count"):
            require(prior[k]==BASE[k],"Original handoff provenance mismatch: "+k)
        require(prior["stage"]=="build_shaders","Original extraction incomplete")
        members=[m for m in tar.getmembers() if (m.name=="extract" or m.name.startswith("extract/") or m.name=="aoc" or m.name.startswith("aoc/")) and not m.issym() and not m.islnk()]
        tar.extractall(WORK,members=members,filter="data")
    original.unlink()
    rom=WORK/"extract/v196608/RomFS.img"
    restore("romfs",rom)
    require((WORK/"aoc/1.img").is_file(),"Original DLC missing")
    require(not (WORK/"shader").exists() and not (WORK/"patched_v196608").exists(),"Old generated files leaked")
    # Invalidate old extraction-derived survey/format memos. The builder
    # checks the original image and ExeFS under its new readers.
    for memo in ("RomFS.img.sources","RomFS.img.formats"):
        (rom.parent/memo).unlink(missing_ok=True)
    sys.path.insert(0,str(ROOT/"colab"))
    import prepare_linux
    prepare_linux.C=C
    progress("3/6","Rewrite original ExeFS and regenerate complete shader split using the new engine")
    stage=prepare_linux.run(ENGINE,WORK,WORK,verified_source_sha256=BASE["source_sha256"])
    require(stage["engine_pin"]==PIN and stage["source_sha256"]==BASE["source_sha256"],"Bad Linux provenance")
    require(stage["shader_count"]>=BASE["shader_count"],"Shader inventory regressed; inspect before compiling")
    rom=WORK/"extract/v196608/RomFS.img"
    # Do not silently require a replacement ROMFS on the device.
    require(rom.stat().st_size==int(BASE["romfs"]["size"]) and digest(rom)==BASE["romfs"]["sha256"],"New extraction changed the existing verified RomFS; stop before publishing incompatible IPA")
    INPUT.mkdir()
    archive=INPUT/"linux-work.tar"
    def filt(t):
        if t.name=="extract/v196608/RomFS.img" or t.issym() or t.islnk():return None
        if "/shader/cache/" in "/"+t.name or t.name=="shader/cache":return None
        return t
    with tarfile.open(archive,"w") as tar:
        for name in ("extract","profile","patched_v196608","patched_v196608.key","nro_v196608","nro_v196608.key","shader","aoc","aoc.key","logs","linux-stage.json"):
            if (WORK/name).exists():tar.add(WORK/name,arcname=name,filter=filt)
    meta={**stage,"shader_chain":CHAIN,"work_sha256":digest(archive),"romfs_sha256":BASE["romfs"]["sha256"],"baseline_run":REQ["baseline_run"],"source_run":os.environ.get("GITHUB_RUN_ID"),"input_kind":"verified-original-extraction","original_work_sha256":BASE["work"]["sha256"]}
    (INPUT/"manifest.json").write_text(json.dumps(meta,indent=2)+"\n")
    progress("4/6",f'Linux verified: {stage["shader_count"]} shader keys, identical RomFS, {archive.stat().st_size:,} bytes of new inputs')
def metal():
    checkout();patch_host()
    m=json.loads((INPUT/"manifest.json").read_text());archive=INPUT/"linux-work.tar"
    require(m["engine_pin"]==PIN and m["shader_chain"]==CHAIN and m["source_sha256"]==BASE["source_sha256"],"Wrong Linux artifact")
    require(m["work_sha256"]==digest(archive) and m["romfs_sha256"]==BASE["romfs"]["sha256"],"Artifact digest mismatch")
    WORK.mkdir();OUT.mkdir()
    require(shutil.disk_usage(T).free>int(BASE["romfs"]["size"])+40*2**30,"Insufficient Mac storage")
    with tarfile.open(archive) as tar:tar.extractall(WORK,filter="data")
    archive.unlink()
    require(not list((WORK/"shader/cache").glob("*.db")),"Legacy Metal cache unexpectedly present")
    api,cred=drive()
    item=BASE["romfs"]
    actual=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute()
    require(not actual.get("trashed") and C["drive_folder_id"] in actual["parents"],"Wrong RomFS asset")
    dest=WORK/"extract/v196608/RomFS.img"
    download_drive_file(api,{**actual,**item},dest,credentials=cred)
    require(digest(dest)==m["romfs_sha256"],"RomFS integrity failure")
    identity={"engine_pin":PIN,"shader_chain":CHAIN,"source_sha256":m["source_sha256"],"work_sha256":m["work_sha256"],"romfs_sha256":m["romfs_sha256"]}
    os.environ["DM_ENTITLEMENTS"]=str(ROOT/"entitlements.plist")
    os.environ.pop("DMSH_CAS",None)
    shard=os.environ.get("PRAG_SHARD_INDEX") is not None
    expected=int(m["shader_count"]);count=int(os.environ["PRAG_SHARD_COUNT"])
    # Restore only chain-matched checkpoint explicitly provided by a retry.
    resume=T/"prag-resume"
    if (resume/"identity.json").is_file():
        require(json.loads((resume/"identity.json").read_text())==identity,"Wrong new-generation checkpoint")
        cache=WORK/"shader/cache";cache.mkdir(parents=True,exist_ok=True)
        for f in resume.glob("cas-*.db"):
            require(f.name=="cas-"+CHAIN+".db","Wrong resume chain")
            shutil.copy2(f,cache/f.name)
    if not shard:
        merge_shards(ENGINE,WORK,T/"prag-shards",identity,expected,count)
    progress("3/6",f'New Metal chain, {expected} shader keys; '+("shard "+os.environ["PRAG_SHARD_INDEX"] if shard else "merge and assemble"))
    ipa=OUT/("Prag2iOS-nextgen-"+os.environ["GITHUB_SHA"][:8]+"-run"+os.environ["GITHUB_RUN_NUMBER"]+".ipa")
    rc=compile_with_budget(ENGINE,WORK,ipa,int(os.environ["PRAG_MAC_DEADLINE"]))
    if rc:
        cp=T/"prag-checkpoint";cp.mkdir(exist_ok=True)
        import sqlite3
        for f in (WORK/"shader/cache").glob("cas-*.db"):
            if f.name!="cas-"+CHAIN+".db":continue
            with sqlite3.connect(f) as src,sqlite3.connect(cp/f.name) as dst:src.backup(dst)
        (cp/"identity.json").write_text(json.dumps(identity,indent=2))
        raise SystemExit(rc)
    if shard:
        export_shard(WORK,T/"prag-shard",identity)
        require((T/"prag-shard"/("cas-"+CHAIN+".db")).is_file(),"Wrong compiled chain")
        return
    progress("5/6","Verify IPA chain, executable, game resources and package CRC")
    with zipfile.ZipFile(ipa) as z:
        names=z.namelist()
        require(z.testzip() is None,"IPA CRC error")
        require(any(n.endswith("/msl/b-"+CHAIN+".img") or "/msl/b-"+CHAIN+"/" in n for n in names),"Fresh shader image absent")
        require(not any("/msl/b-"+OLD in n for n in names),"Old shader ABI leaked into package")
        require(not any(n.lower().endswith("/romfs.img") for n in names),"IPA must be thin")
        require(any(n.endswith("/DmIOS") for n in names),"Native executable missing")
        require(any(n.endswith("/aoc/1.img") for n in names),"Original DLC missing")
        require(any(n.endswith("/romfs.id") for n in names),"RomFS identity missing")
        require(any(n.endswith("/dm/shader_map.tsv") for n in names),"Shader map missing")
        # All libraries must originate from this generation, not the old IPA.
    report={**identity,"project":"Prag2iOS","title_id":C["title_id"],"package_version":C["package_version"],"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(ipa),"ipa_size":ipa.stat().st_size,"shader_count":expected,"shader_recompile":True,"original_ipa_reused":False,"legacy_shader_overrides_reused":False,"baseline_run":REQ["baseline_run"],"device_validation":False,"fps60_verified":False,"language":"pt-BR","romfs_unchanged":True}
    (OUT/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    progress("6/6","New-generation IPA verified; device validation pending")
if __name__=="__main__":
    require(os.environ.get("GITHUB_REF")=="refs/heads/Prag2iOS","Wrong branch")
    if sys.argv[1]=="linux":prepare()
    elif sys.argv[1]=="preflight":checkout();patch_host()
    elif sys.argv[1]=="metal":metal()
    else:raise RuntimeError("Unknown stage")
