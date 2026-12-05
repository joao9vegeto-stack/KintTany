#!/usr/bin/env python3
"""Rebuild only the Route C iOS shell around an existing Bananza framework.
Never call the game builder, NSO rewriter or shader translator.
"""
import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

from kleo2ios_game_icon import prepare, install
from repack_ipa_ios26 import read_entitlements, run

TITLE = "040074A01BF12000"
CHAIN = "b-89f44f9b6bb0"
ROOT = "Payload/DmShell.app"
FW = f"Frameworks/DmGame{TITLE}.framework"
PROFILES = {
    "ios26-6g": {"mem_reserve": "0x180000000", "mem_alias": "0x10000000",
                 "mem_stack": "0x10000000", "app_pool": "0x150000000"},
    "full-9g": {"mem_reserve": "0x270000000", "mem_alias": "0x10000000",
                "mem_stack": "0x10000000", "app_pool": "0x240000000"},
}
EXT = "com.apple.developer.kernel.extended-virtual-addressing"

def digest(stream):
    h = hashlib.sha256()
    for data in iter(lambda: stream.read(8*1024*1024), b""):
        h.update(data)
    return h.hexdigest()

def protected(path):
    return (path.startswith("msl/") or path.startswith("dm/") and
            (path.endswith(".tsv") or path.endswith(".img") or path.endswith(".metallib")))

def hashes(z, prefix, manifest):
    out = {}
    for name in z.namelist():
        if name.startswith(prefix) and not name.endswith("/") and (protected(name[len(prefix):]) or name[len(prefix):] == manifest["shader_map"]):
            with z.open(name) as f:
                out[name[len(prefix):]] = digest(f)
    if not any(n.startswith("msl/") and CHAIN in n and n.endswith(".img") for n in out) or manifest["shader_map"] not in out:
        raise ValueError("missing original shaders/map")
    return out

def inspect_source(z):
    names=z.namelist()
    if len(names)!=len(set(names)) or any(n.startswith("/") or ".." in Path(n).parts or "\\" in n for n in names):
        raise ValueError("unsafe source ZIP")
    suffix=f"/{FW}/game.manifest.json"
    candidates=[n for n in names if n.startswith("Payload/") and n.endswith(suffix)
                and len(n[:-len(suffix)].split("/"))==2
                and n[:-len(suffix)].endswith(".app")]
    if len(candidates)!=1:
        raise ValueError("expected exactly one Bananza framework under Payload: "+str(candidates))
    root=candidates[0][:-len(suffix)]
    prefix=f"{root}/{FW}/"
    m=json.loads(z.read(candidates[0]))
    if (str(m.get("title_id","")).upper()!=TITLE or m.get("chain")!=CHAIN
        or str(m.get("package_version"))!="v458752"
        or m.get("framework")!=FW.split("/")[-1]):
        raise ValueError("wrong Bananza manifest: "+str(m))
    for key in ("framework_executable","profile","launcher","shader_map"):
        rel=Path(m[key])
        if rel.is_absolute() or ".." in rel.parts or not m[key] or prefix+m[key] not in names:
            raise ValueError("missing/unsafe manifest member "+key)
    ex=m["framework_executable"]
    if Path(ex).name!=ex: raise ValueError("unsafe executable")
    info=plistlib.loads(z.read(root+"/Info.plist"))
    # LiveContainer can rename the app and change its main executable.
    # Only the original game framework is carried into a new shell.
    before=hashes(z,prefix,m)
    with z.open(prefix+ex) as f: executable_before=digest(f)
    with z.open(prefix+m["shader_map"]) as f:
        lines=sum(1 for line in f if line.strip() and not line.lstrip().startswith(b"#"))
    if not 23638<=lines<=23639:
        raise ValueError(f"shader map count {lines}, expected 23638 (optional header)")
    if any(n.startswith(prefix+"pso/") and n.endswith(".mtl4a") for n in names):
        raise ValueError("unexpected iOS27 Metal4 archive")
    audit=dict(source_root=root,manifest=m,shader_map_noncomment_lines=lines,
               shader_hashes=before,framework_sha256=executable_before,
               original_shell_executable=info.get("CFBundleExecutable"),
               zip_entries=len(names))
    return root,m,before,executable_before,audit

def patch_profile(path, preset):
    text = path.read_text()
    for key, val in PROFILES[preset].items():
        text, n = re.subn(r"(?m)^"+key+r"([ \t]+)0x[0-9a-fA-F]+([ \t]*)$",
                         lambda m: key+m[1]+val+m[2], text)
        if n != 1:
            raise ValueError("missing/duplicate memory key "+key)
    path.write_text(text)
    p = {k:int(v,0) for k,v in PROFILES[preset].items()}
    if p["mem_reserve"]-0x10000000-p["mem_alias"]-p["mem_stack"] != p["app_pool"]:
        raise ValueError("bad memory partition")

def patch_launcher(path):
    data=json.loads(path.read_text())
    if str(data.get("game","")).upper()!=TITLE or data.get("schema",1)!=1:
        raise ValueError("wrong launcher profile")
    rows=data["settings"]
    changes={}
    # Handheld is known to reduce GPU load on Bananza (#924); no claim it
    # resolves the guest allocator failure. Existing saved preferences win.
    defaults={"DM_OPMODE":"0", "DM_PSO_PREBUILD":"0", "DM_SHOW_FPS":"1",
              "DM_PRESENT_UPSCALE":"off"}
    for row in rows:
        key=row["env"]
        if key not in defaults: continue
        value=defaults[key]
        if row["kind"]=="choice" and value not in [x[0] for x in row["options"]]:
            raise ValueError("unsupported choice "+key)
        if row["kind"]=="toggle" and value not in [row.get("on","1"),row.get("off","0")]:
            raise ValueError("unsupported toggle "+key)
        changes[key]={"before":row["default"],"after":value}
        row["default"]=value
    if "DM_PSO_PREBUILD" not in changes:
        rows.append(dict(env="DM_PSO_PREBUILD",kind="toggle",section="Performance",
                         label="Prepare all pipelines before play",
                         note="Optional. Off starts sooner and retains existing pipeline archives.",
                         default="0",on="1",off="0"))
        changes["DM_PSO_PREBUILD"]={"before":None,"after":"0"}
    if "DM_OPMODE" not in changes:
        rows.append(dict(env="DM_OPMODE",kind="choice",section="Performance",
                         label="Console mode",note="Handheld reduces the graphics tier.",
                         default="0",options=[["0","Handheld"],["1","Docked"]]))
        changes["DM_OPMODE"]={"before":None,"after":"0"}
    # The old saved DM_OPMODE remains respected; expose independent game-native
    # graphics scale with a new key so a previously saved docked mode does not
    # defeat the new performance default. These are restart-time settings.
    performance=[
        dict(env="DM_GFX_SCALE",kind="choice",section="Performance",label="Qualidade gráfica nativa",
             note="Altera o nível de qualidade que o próprio Bananza usa, incluindo o framebuffer e a resolução dinâmica. Reinicie o jogo para aplicar.",
             default="2",options=[["2","Desempenho (2/3)"],["1","Equilibrado (80%)"],["0","Qualidade (100%)"]]),
        dict(env="DM_DK2IOS_LINK30",kind="choice",section="Performance",label="Cadência de tela",
             note="Mantém o relógio da tela em 60 Hz sem alterar o limite solicitado pelo jogo. Adaptativa reproduz o comportamento anterior.",
             default="0",options=[["0","60 Hz estável"],["1","Adaptativa 30/60 Hz"]]),
        dict(env="DM_NVN_CUT",kind="choice",section="Performance",label="Segmentação Metal",
             note="64 é o comportamento original. 128 ou 256 reduzem divisões da submissão, mas podem aumentar a latência. Ajuste experimental.",
             default="64",options=[["64","64 (original)"],["128","128 (experimental)"],["256","256 (experimental)"]]),
        dict(env="DM_DK2IOS_MESH_READONLY",kind="toggle",section="Performance",label="Agrupar geometria otimizada",
             note="Agrupa desenhos com buffers de fragmento somente leitura. Desative para retornar ao comportamento V8.",default="1",on="1",off="0"),
        dict(env="DM_UPSCALER",kind="choice",section="Performance",label="Reconstrução da imagem",
             note="MetalFX espacial substitui os shaders de upscale reconhecidos, quando compatíveis. Caso contrário usa o algoritmo original.",
             default="metalfx",options=[["metalfx","MetalFX (desempenho)"],["game","NDSR original (qualidade)"]]),
        dict(env="DM_DK2IOS_ALLOC_SHARE",kind="choice",section="Performance",label="Reutilização de alocadores Metal",
             note="Reduz esperas na fila gráfica sem liberar memória em uso pela GPU. Reinicie o jogo.",default="4",options=[["4","Otimizado (4)"],["2","Conservador (2)"],["1","Original V9 (1)"]]),
        dict(env="DM_DK2IOS_DOUBLE_UPSCALE",kind="toggle",section="Performance",label="Permitir duplo MetalFX",
             note="Desativado evita executar MetalFX na reconstrução do jogo e novamente na apresentação. Ative apenas para comparar a nitidez.",default="0",on="1",off="0"),
        dict(env="DM_NVN_WAITS",kind="toggle",section="Performance",label="Diagnóstico de esperas GPU",
             note="Registra quais esperas de GPU e codificação bloqueiam o runtime. Ative para diagnóstico; desative no uso normal.",
             default="1",on="1",off="0"),
    ]
    for row in performance:
        key=row["env"]
        existing=[x for x in rows if x["env"]==key]
        if len(existing)>1: raise ValueError("duplicate performance option "+key)
        before=existing[0]["default"] if existing else None
        if existing: rows[rows.index(existing[0])]=row
        else: rows.append(row)
        changes[key]={"before":before,"after":row["default"]}
    path.write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    return changes

def patch_theme(nx):
    p=nx/"frontend-ios/Sources/ShellUI/ShellStyle.swift"
    s=p.read_text()
    swaps={
      "Color(red: 0.055, green: 0.055, blue: 0.06)":"Color(red: 0.08, green: 0.055, blue: 0.035)",
      "Color(red: 0.10, green: 0.10, blue: 0.11)":"Color(red: 0.17, green: 0.105, blue: 0.055)",
      "Color(red: 1, green: 0.94, blue: 0.84)":"Color(red: 1, green: 0.79, blue: 0.20)",
      "Color(red: 0.25, green: 0.84, blue: 0.47)":"Color(red: 0.42, green: 0.80, blue: 0.28)",
    }
    for old,new in swaps.items():
        if s.count(old)!=1: raise ValueError("unexpected shell style source")
        s=s.replace(old,new)
    p.write_text(s)

def patch_single_game_ui(nx):
    p=nx/"frontend-ios/Sources/ShellUI/PortraitLibrary.swift"
    s=p.read_text()
    anchor="    var body: some View {\n        GlassEffectContainer(spacing: 12) {"
    if s.count(anchor)!=1: raise ValueError("unexpected portrait body")
    s=s.replace(anchor,"    @ViewBuilder var body: some View {\n        if games.count == 1 { dedicatedGame } else { legacyLibrary }\n    }\n\n    private var legacyLibrary: some View {\n        GlassEffectContainer(spacing: 12) {",1)
    anchor="    private var tabletopHero: some View {"
    new=r'''    // DK2iOS: independent single-title screen. No scroll position, geometry callbacks,
    // matched-geometry effects or dynamic hero collapse in the dedicated portrait.
    private var dedicatedGame: some View {
        ZStack(alignment: .bottom) {
            Color(red: 0.06, green: 0.045, blue: 0.025).ignoresSafeArea()
            GeometryReader { geo in
                ArtView(game: selected.game, lettering: false)
                    .frame(width: geo.size.width, height: geo.size.height * 0.76)
                    .clipped()
                    .overlay {
                        LinearGradient(stops: [
                            .init(color: .black.opacity(0.28), location: 0),
                            .init(color: .clear, location: 0.26),
                            .init(color: .black.opacity(0.10), location: 0.53),
                            .init(color: Color(red: 0.06, green: 0.045, blue: 0.025), location: 1)
                        ], startPoint: .top, endPoint: .bottom)
                    }
                    .frame(maxHeight: .infinity, alignment: .top)
            }
            .ignoresSafeArea()
            .allowsHitTesting(false)
            VStack(alignment: .leading, spacing: 0) {
                if !nativeBars {
                    HStack(spacing: 10) {
                        Spacer()
                        ControllerChip(count: controllers, action: openControllers)
                        ShellSettingsChip(action: openShellSettings)
                    }.padding(.bottom, 8)
                }
                Spacer(minLength: 16)
                VStack(alignment: .leading, spacing: 12) {
                    HStack(spacing: 7) {
                        Image(systemName: "bolt.fill")
                        Text("DK2iOS").tracking(2.5)
                        Spacer()
                        Text("SWITCH 2 • iOS").tracking(1.2)
                    }
                    .font(.caption2.weight(.heavy))
                    .foregroundStyle(ShellPalette.cream)
                    Text("Donkey Kong")
                        .font(.system(size: 38, weight: .heavy, design: .rounded))
                        .foregroundStyle(.white)
                        .minimumScaleFactor(0.6)
                        .lineLimit(1)
                    Text("BANANZA")
                        .font(.system(size: 44, weight: .black, design: .rounded))
                        .tracking(2)
                        .foregroundStyle(ShellPalette.cream)
                        .minimumScaleFactor(0.6)
                        .lineLimit(1)
                        .accessibilityAddTraits(.isHeader)
                    if selected.game.state != .playable {
                        Text(selected.game.state.explanation)
                            .font(.footnote).foregroundStyle(.white.opacity(0.85))
                            .lineLimit(3)
                    }
                    HStack(spacing: 10) {
                        Image(systemName: "internaldrive")
                        Text("Memória adaptativa • proteção de armazenamento ativa")
                            .font(.caption).fixedSize(horizontal: false, vertical: true)
                    }
                    .foregroundStyle(.white.opacity(0.8))
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
                    GameLaunchActions(game: selected.game, primary: { primary(selected) },
                        settings: openSettings, expands: true, glassNamespace: actionGlassNamespace)
                        .padding(.top, 6)
                }
                .padding(20)
                .background {
                    RoundedRectangle(cornerRadius: 26)
                        .fill(Color(red: 0.09, green: 0.065, blue: 0.035).opacity(0.97))
                        .overlay { RoundedRectangle(cornerRadius: 26).strokeBorder(ShellPalette.cream.opacity(0.26), lineWidth: 1) }
                }
                .accessibilityIdentifier("dk2ios.dedicated")
                .padding(.bottom, 10)
            }
            .padding(.horizontal, 20)
            .padding(.top, 8)
            .frame(maxWidth: 600)
            .allowsHitTesting(!obscured)
        }
    }

''' + anchor
    if s.count(anchor)!=1: raise ValueError("missing dedicated view anchor")
    p.write_text(s.replace(anchor,new,1))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=Path,required=True)
    ap.add_argument("--nx",type=Path,required=True)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--profile",choices=PROFILES,default="ios26-6g")
    ap.add_argument("--native-relink",action="store_true")
    ap.add_argument("--modern-nx",type=Path,required=True)
    a=ap.parse_args()
    nx=a.nx.resolve(); modern=a.modern_nx.resolve(); out=a.out.resolve(); src=a.source.resolve()
    assert (modern/".upstream-ref").read_text().strip()=="2b67b381940b47a95b00a6630a0740304e8727f7"
    assert subprocess.check_output(["git","-C",str(modern),"rev-parse","HEAD"],text=True).strip()=="f1d578f707cefb2f61e1bc5e77aa1a2004441acd"
    out.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(src) as z:
        source_root,m,before,executable_before,audit=inspect_source(z)
        if z.testzip(): raise ValueError("source archive CRC validation failed")
    (out/"source-audit.json").write_text(json.dumps(audit,indent=2)+"\n")
    print("RECOVERED_SOURCE_VERIFIED",json.dumps(audit),flush=True)
    work=out/"source"; work.mkdir()
    run(["ditto","-x","-k",str(src),str(work)])
    old=work/source_root
    framework=old/FW
    ex=m["framework_executable"]
    # ZIP from Files can omit Unix executable mode. Restore only the known framework binary.
    (framework/ex).chmod(0o755)
    if a.profile=="full-9g":
        raise ValueError("Recovered LiveContainer source cannot establish Extended VA; use 6G")
    def member(k):
        rel=Path(m[k])
        if rel.is_absolute() or ".." in rel.parts: raise ValueError("unsafe manifest path")
        return framework/rel
    patch_profile(member("profile"),a.profile)
    changes=patch_launcher(member("launcher"))
    native_report=None
    if a.native_relink:
        from kleo2ios_native_relink import relink
        data=json.loads(member("launcher").read_text())
        data["settings"].append(dict(env="DM_KLEO_MEMORY_MODE",kind="choice",section="Performance",label="Memória do jogo",note="Auto testa reservas reais de 9 a 5,5 GiB com arquivos esparsos, de acordo com o iOS. Proteção de armazenamento: meta 3 GiB, com limites reais e previstos de segurança. O perfil reduzido é experimental.",default="auto",options=[["auto","Automática (recuperação)"],["6g","6 GiB (compatibilidade)"]]))
        member("launcher").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
        native_report=relink(framework,nx,out,m)
    # Conventional catalogue filenames, not a manifest-only icon alias.
    art=out/"official-square.jpg"
    icon=prepare(art)
    run(["sips","-s","format","png","-z","512","512",str(art),"--out",str(framework/"icon.png")])
    shutil.copy2(art,framework/"banner.jpg")
    m["icon"]="icon.png"
    m["console"]="switch2"
    m["gfx_api"]="nvn"
    (framework/"game.manifest.json").write_text(json.dumps(m,indent=2)+"\n")
    fp=framework/"Info.plist"
    fi=plistlib.loads(fp.read_bytes()); fi["CFBundleIconFile"]="icon.png"; fp.write_bytes(plistlib.dumps(fi))
    patch_theme(modern)
    patch_single_game_ui(modern)
    shell=out/"shell-project"
    env=dict(os.environ,SHELL_DIR=str(shell),DM_SHELL_FRAMEWORKS=str(framework),
             DM_SHELL_PACKAGE=str(modern/"frontend-ios"),DM_ENGINE_DIR=str(modern/"engine"),DM_SHELL_NAME="Donkey Kong Bananza",
             DM_BUNDLE_ID="org.nxnative.shell",
             DM_APP_VERSION="1.9",DM_TEAM_ID="0000000000",FONT_PY=os.sys.executable,
             STD_FONT="/System/Library/Fonts/Supplemental/Arial Unicode.ttf")
    shell.mkdir()
    subprocess.run(["bash",str(modern/"frontend-ios/Shell/build_shell.sh"),"--build"],
                   cwd=modern,env=env,check=True)
    app=shell/"dd/Build/Products/Release-iphoneos/DmShell.app"
    if not (app/"DmShell").is_file(): raise ValueError("shell build did not produce app")
    ent=shell/"Gen/DmShell.entitlements"
    entitlements=plistlib.loads(ent.read_bytes())
    if entitlements.get("com.apple.developer.kernel.increased-memory-limit") is not True:
        raise ValueError("new shell lacks Increased Memory Limit")
    target=app/FW
    if target.exists(): shutil.rmtree(target)
    shutil.copytree(framework,target,symlinks=True)
    icon_entries=install(app,art)
    assert (target/"icon.png").is_file() and (target/"banner.jpg").is_file()
    pl=app/"Info.plist"; info=plistlib.loads(pl.read_bytes())
    info["CFBundleDisplayName"]="Donkey Kong Bananza"
    info["DK2iOSBuildCommit"]=os.environ.get("GITHUB_SHA","local")
    info["DK2iOSBuildRun"]=os.environ.get("GITHUB_RUN_ID","local")
    pl.write_bytes(plistlib.dumps(info))
    # Nested framework needs resealing because of launcher/profile resource edits.
    run(["xattr","-cr",str(app)])
    for fw in sorted((app/"Frameworks").glob("*.framework")):
        run(["codesign","--force","--sign","-","--timestamp=none",str(fw)])
        run(["codesign","--verify","--strict",str(fw)])
    run(["codesign","--force","--sign","-","--timestamp=none","--entitlements",str(ent),str(app)])
    run(["codesign","--verify","--deep","--strict",str(app)])
    read_entitlements(app/"DmShell",out/"final.entitlements")
    final_ent=plistlib.loads((out/"final.entitlements").read_bytes())
    if final_ent.get("com.apple.developer.kernel.increased-memory-limit") is not True:
        raise ValueError("memory entitlement lost")
    # A signature may change Mach-O bytes; compare actual embedded guest sections.
    from symbolicate_ios_crash import parse_macho_sections
    def guest_sections(p):
        sections=parse_macho_sections(p)
        # Support the exact parser's return shape, fail closed otherwise.
        if isinstance(sections,tuple): sections=sections[-1]
        if not isinstance(sections,dict): raise ValueError("unrecognized Mach-O section parser")
        result={}
        with p.open("rb") as f:
            for key,s in sections.items():
                if s["name"].startswith("__dm") or s["segment"].startswith("__DM"):
                    f.seek(s["file_offset"])
                    h=hashlib.sha256(); remaining=s["size"]
                    while remaining:
                        b=f.read(min(8*1024*1024,remaining))
                        if not b: raise ValueError("short Mach-O section")
                        h.update(b); remaining-=len(b)
                    result[str(key)]=h.hexdigest()
        if not any("__dmmainx0" in k for k in result): raise ValueError("missing guest text")
        return result
    if guest_sections(framework/ex)!=guest_sections(target/ex):
        raise ValueError("guest code or data sections changed")
    output=out/"DonkeyKongBananza-DK2iOS.ipa"
    run([os.sys.executable,str(nx/"engine/dm/ios/tools/pack_ipa.py"),str(output),
         "--no-reuse",f"Payload/DmShell.app={app}"],cwd=nx/"engine")
    with zipfile.ZipFile(output) as z:
        if hashes(z,f"{ROOT}/{FW}/",m)!=before: raise ValueError("game shader/map SHA-256 changed")
        if z.testzip(): raise ValueError("IPA CRC validation failed")
        for n,h in icon_entries.items():
            with z.open(ROOT+"/"+n) as f:
                if digest(f)!=h: raise ValueError("icon not retained in IPA")
    report=dict(project="DK2iOS",title_id=TITLE,shader_chain=CHAIN,profile=a.profile,
                nx2apple_shell_tag="v1.5.3",nx2apple_shell_commit="f1d578f707cefb2f61e1bc5e77aa1a2004441acd",
                nxnative_shell_pin="2b67b381940b47a95b00a6630a0740304e8727f7",
                hooklink_reference_head="c514da9d96dc7e7f02fe27bbd0f5f0727ea7cc25",
                hooklink_reference_engine="ee3ce6a02bc737d38795f0a96cce494cee7a799c",
                native_abi_note="legacy shader ABI preserved; full newer-engine migration needs compatible shaders",
                shader_libraries_recompiled=False,shader_resources_verified=len(before),
                guest_sections_preserved=True,original_framework_sha256=executable_before,
                launcher_changes=changes,icon=icon,source_ipa=str(src),ipa_size=output.stat().st_size,
                source_audit=audit, commit=os.environ.get("GITHUB_SHA"), run_id=os.environ.get("GITHUB_RUN_ID"),
                native_relink=native_report,crash_fixed=False,device_validation_required=True)
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))
if __name__=="__main__": main()
