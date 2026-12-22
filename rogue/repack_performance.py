"""Host-only Rogue repack. Original shader images and guest sections are immutable."""
from __future__ import annotations
import argparse, hashlib, json, os, plistlib, shutil, subprocess, sys, zipfile
from pathlib import Path
import repack_native as native
import repack_pack as pack

PIN="08a5a9f694c56e31f7cea6224b7a4fc8c2658a7b"
SOURCE_RUN="51036035087"
SOURCE_SHA="e806e74d1264219fb24700b1a0c4bfa77f4ee6e2"
TITLE="010044700DEB0001"
CHAIN="c0e6d4725a27"
P="Payload/DmIOS.app/"

def require(ok,msg):
    if not ok: raise RuntimeError(msg)
def replace(path,old,new):
    s=path.read_text()
    require(s.count(old)==1,"source anchor mismatch: "+str(path))
    path.write_text(s.replace(old,new,1))
def settings(app):
    path=app/"dm/launcher.json"
    data=json.loads(path.read_text())
    require(data["game"]==TITLE and data["schema"]==1,"wrong launcher")
    rows=data["settings"]; by={r["env"]:r for r in rows}
    require(len(by)==len(rows),"duplicate setting")
    def edit(k,**updates): by[k].update(updates)
    def choice(k,label,opts,default,note,section="Game"):
        row=dict(env=k,kind="choice",section=section,label=label,options=opts,default=default,note=note,level="basic")
        if k in by: by[k].update(row)
        else: rows.append(row);by[k]=row
    fps=by["DM_FPS_TARGET"]
    require({o[0] for o in fps["options"]}=={"30","60","120"},"unexpected original FPS options")
    fps.update(label="FPS nativos",note="30/60/120 são metas de renderização. 120 requer tela de 120 Hz; o limite térmico e a carga podem reduzir a taxa. Não gera quadros artificiais.",default="60")
    edit("DM_FRAMEGEN",kind="choice",label="Geração de quadros (experimental)",options=[["0","Desativada"],["1","30 → 60 interpolados"],["2","60 → 120 interpolados"]],default="0",note="Modo 2 exige FPS nativos 60 e tela de 120 Hz. Cria quadros intermediários, não aumenta a frequência da simulação. Pausa em estado térmico sério e economia de energia.")
    by["DM_FRAMEGEN"].pop("needs",None)
    by["DM_FRAMEGEN"].pop("on",None);by["DM_FRAMEGEN"].pop("off",None)
    edit("DM_OPMODE",label="Qualidade interna do jogo (modo Switch)",note="Handheld usa o perfil portátil do jogo; Docked usa o perfil TV. A resolução real é registrada no log.")
    edit("DM_PRESENT_UPSCALE",label="Upscaling da imagem",default="metalfx",note="MetalFX espacial melhora a imagem quando a saída é maior que a textura do jogo; aumenta o custo da GPU. Standard usa bilinear.")
    edit("DM_PSO_PREBUILD",label="Preparar pipelines antes de jogar",default="1",note="Ative para preparar os pares disponíveis antes do primeiro quadro. Primeira execução pode demorar; reutiliza o cache. Não garante todos os pipelines futuros.")
    edit("DM_FPS_HOLD",label="Reduzir FPS quando atrasado",default="off",note="Rogue segue o tempo decorrido. Desligado evita degraus desnecessários; proteção térmica permanece ativa.")
    choice("DM_ROGUE_OUTPUT","Resolução de saída (não é resolução 3D)",[["0","Automática / tela"],["480","SD · 480p"],["720","HD · 720p"],["1080","FHD · 1080p"],["1440","2K · 1440p"],["2160","4K · 2160p (experimental)"]],"0","Define o tamanho real do drawable Metal, com a proporção da imagem. 4K é saída supersample/upscale, não renderização interna 4K nem painel físico 4K. Use MetalFX para a reconstrução espacial.")
    choice("DM_NVN_CUT","Tamanho dos lotes GPU",[["64","64 · original"],["128","128 · experimental"],["256","256 · experimental"]],"64","Aumentar pode reduzir submissões e barreiras, mas pode aumentar a latência ou reduzir paralelismo. Compare com a mesma cena.","Performance")
    edit("DM_ROGUE_OUTPUT",default="1080",note="Resolução de saída Metal. 4K não é resolução 3D nativa. No modo adaptativo, o teto baixa quando há aquecimento ou FPS insuficiente; modo fixo mantém a resolução escolhida.")
    edit("DM_NVN_CUT",options=[["auto","Adaptativo · recomendado"],["64","64 · baixa latência"],["128","128 · equilíbrio"],["256","256 · menos submissões"]],default="auto",note="Adaptativo usa 128 draws a 120 FPS e 256 a 30/60. Mantém as submissões necessárias para cópias e sincronização. Reduz o número de lotes pequenos sem alterar a qualidade do jogo.")
    choice("DM_NVN_PASS_SPLIT","Divisão de passes longos", [["512","Eficiente · 512 draws"],["256","Original · 256 draws"]],"512","Evita dividir cedo um render pass, o que obriga a salvar e recarregar seus render targets. O host continua dividindo se a GPU estiver ociosa; modo original para comparação.","Performance")
    choice("DM_YIELD_BACKOFF","Espera de threads", [["150:1000","Eficiente · recomendada"],["250:2000","Original"]],"150:1000","Espera curta apenas em ciclos de yield sem progresso. Preserva o escalonador e não modifica o relógio do jogo.","Performance")
    choice("DM_RT_FRAME","Prioridade de renderização", [["1","Alta · máxima fluidez"],["0","Moderada · menor pressão CPU"]],"1","Alta reserva prazo de CPU para tradução e encoding. Moderada deixa esses dois threads no QoS normal, mantendo a prioridade do acquire; pode reduzir FPS. Não altera o agendamento do áudio.","Performance")
    edit("DM_PSO_PREBUILD",default="1",note="Prepara os pares disponíveis antes de jogar, preservando o cache existente. Pode demorar na primeira execução; pipelines desconhecidos ainda podem surgir.")
    choice("DM_ROGUE_ADAPTIVE","Resolução adaptativa", [["1","Adaptativa · recomendada"],["0","Fixa · qualidade máxima"]],"1","Em carga sustentada, reduz apenas a resolução de apresentação: 4K → 2K → FHD; estado térmico sério limita a FHD, crítico a HD. Não altera a resolução 3D do jogo nem desliga a proteção térmica.")
    choice("DM_ROGUE_FX_BUDGET","Qualidade MetalFX", [["1080","Desempenho · até FHD"],["1440","Equilíbrio · até 2K"],["0","Máxima · resolução integral"]],"1440","Controla somente a textura intermediária MetalFX. Em 4K, Equilíbrio reconstrói até 1440p e a passagem HDR final amplia para 2160p. Máxima reconstrói todos os pixels e custa mais GPU. Em FHD sem ampliação, o scaler não é usado.")
    choice("DM_ROGUE_CLOCK_POLL","Espera ativa do Anvil", [["1","Adaptativa · recomendada"],["0","Original · comparação"]],"1","Apenas a TaskThread1 em modo 120: cede a CPU após uma sequência intensa de leituras do mesmo relógio, no mesmo ponto de execução. Não altera os ticks, frequência do jogo nem limite térmico.","Performance")
    by["DM_ROGUE_FX_BUDGET"]["needs"]="DM_PRESENT_UPSCALE=metalfx"
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    # Do not lock selectable options by setting them in the bundle env.
    ep=app/"dm/env.txt"
    if ep.exists():
        old=ep.read_text().splitlines()
        owned={r["env"] for r in rows}
        ep.write_text("\n".join(l for l in old if l.split("=",1)[0].strip() not in owned)+"\n")
    return data

def digest_members(z,names):
    result={}
    for name in names:
        with z.open(name) as f: result[name]=hashlib.file_digest(f,"sha256").hexdigest()
    return result

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--artifact",type=Path,required=True);a.add_argument("--engine",type=Path,required=True);a.add_argument("--out",type=Path,required=True);a.add_argument("--work",type=Path,required=True)
    a=a.parse_args()
    require(sys.platform=="darwin" and os.environ.get("GITHUB_REF")=="refs/heads/Rogue2iOS","wrong platform/branch")
    engine=a.engine.resolve();work=a.work.resolve();out=a.out.resolve()
    work.mkdir(parents=True,exist_ok=True);out.mkdir(parents=True,exist_ok=True)
    ipas=list(a.artifact.rglob("*.ipa"));reports=list(a.artifact.rglob("build-report.json"))
    require(len(ipas)==len(reports)==1,"expected one original IPA and report")
    src=ipas[0];report=json.loads(reports[0].read_text())
    require(report["title_id"]==TITLE and report["engine_pin"]==PIN and str(report["run_id"])==SOURCE_RUN and report["github_sha"]==SOURCE_SHA,"source report mismatch")
    require(report["shader_count"]==114881 and report["external_romfs"] and report["external_aoc"],"source is not the proven thin build")
    require(native.sha256(src)==report["ipa_sha256"] and src.stat().st_size==report["ipa_size"],"source IPA integrity mismatch")
    require(subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==PIN,"wrong engine pin")
    chain=(engine/"dm/gfx/nvn/dmsh_chain.h").read_bytes()
    require(CHAIN.encode() in chain,"shader chain mismatch")
    package=work/"package";old=work/"original-DmIOS";patches=work/"original_rewritten";patches.mkdir()
    origdm=work/"original_dm";origdm.mkdir()
    print("[1/5] Validando IPA, extraindo módulos ARM64 originais e recursos",flush=True)
    with zipfile.ZipFile(src) as z:
        marker,images=pack.audit(z); require(all("/msl/b-"+CHAIN+".img" in n for n in images),"unexpected shader chain")
        require(P+"mods/000/localization.lang" in z.namelist(),"missing working locale overlay")
        plist=plistlib.loads(z.read(P+"Info.plist"));require(plist["DMLanguage"]=="pt-BR","unexpected language")
        native.extract_member(z,P+"DmIOS",old,1_500_000_000)
        guest=native.extract_guest_sections(old,src,z,patches)
        from repack_clock_audit import audit
        audit(patches,out)
        methods={i.filename:i.compress_type for i in z.infolist() if not i.is_dir()}
        immutable=[n for n in methods if n.startswith(P+"msl/") or n.startswith(P+"mods/") or n==P+"romfs.id" or n.startswith(P+"dm/") and n not in (P+"dm/launcher.json",P+"dm/env.txt")]
        hashes=digest_members(z,immutable)
        pack.unpack(z,package)
    app=package/"Payload/DmIOS.app"; shutil.copytree(app/"dm",origdm,dirs_exist_ok=True)
    print("[2/5] Portando caminho 120 Hz e saída Metal 4K para o host original",flush=True)
    from target_config import standalone_profile
    from launcher_patch import apply as launcher
    from player_patch import apply as player
    from locale_patch import EDITS
    standalone_profile(engine);launcher(engine);player(engine)
    # Preserve the proven locale overlay and diagnostic runtime. No asset downloads.
    for name,edits in EDITS.items():
        for oldtext,newtext in edits: replace(engine/name,oldtext,newtext)
    replace(engine/"dm/games/010044700DEB0001/game.tsv","fps_target\t60\npresent_interval\tdisplay","fps_target\t60\nfps_max\t120\npresent_interval\tdisplay\nfps_hold\toff")
    from repack_adaptive import apply as adaptive
    adaptive(engine)
    from repack_fx_budget import apply as fx_budget
    fx_budget(engine)
    from repack_timing import apply as timing
    timing(engine)
    from repack_efficiency import apply as efficiency
    efficiency(engine)
    from repack_clock_poll import apply as clock_poll
    clock_poll(engine)
    anvil_plan=None
    if os.environ.get("ROGUE_ANVIL_UNLOCK_BUILD")=="1":
        from anvil_timing import scan,apply as anvil_apply
        anvil_plan=scan(patches,out)
        anvil_apply(engine,anvil_plan)
    require((engine/"dm/gfx/nvn/dmsh_chain.h").read_bytes()==chain,"shader ABI changed")
    config=settings(app)
    print("[3/5] Relink somente host iOS; sem shader split, guest rewrite ou compilação Metal do jogo",flush=True)
    binary,log,checked=native.generate_and_build(engine,work,patches,plist,old)
    require((engine/"dm/gfx/nvn/dmsh_chain.h").read_bytes()==chain,"shader ABI changed by host build")
    # Reuse the source IPA's original entitlements and all resources.
    ent=subprocess.run(["codesign","-d","--entitlements",":-",str(app/"DmIOS")],capture_output=True,check=True).stdout
    require(plistlib.loads(ent).get("com.apple.developer.kernel.increased-memory-limit")==True,"source increased-memory entitlement absent")
    entpath=work/"entitlements.plist";entpath.write_bytes(ent)
    shutil.copy2(binary,app/"DmIOS");(app/"DmIOS").chmod(0o755)
    print("[4/5] Reassinando e empacotando a IPA original",flush=True)
    subprocess.run(["codesign","--force","--sign","-","--timestamp=none","--entitlements",str(entpath),str(app)],check=True)
    subprocess.run(["codesign","--verify","--deep","--strict",str(app)],check=True)
    signed=native.assert_guest_pages_identical(old,app/"DmIOS")
    require(signed==checked,"guest section changed on signing")
    final=out/("Rogue2iOS-Perf-"+os.environ["GITHUB_SHA"][:8]+".ipa")
    pack.rezip(package,final,methods)
    print("[5/5] Verificando identidade, SHA-256 de cada recurso Metal e integridade ZIP",flush=True)
    with zipfile.ZipFile(final) as z:
        require(pack.audit(z)==(marker,images),"RomFS or shader image identity changed")
        require(digest_members(z,immutable)==hashes,"immutable resource changed")
        require(z.testzip() is None,"ZIP CRC failure")
        require(json.loads(z.read(P+"dm/launcher.json"))==config,"launcher changed")
    report.update(source_run=SOURCE_RUN,source_ipa_sha256=native.sha256(src),github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],ipa_sha256=native.sha256(final),ipa_size=final.stat().st_size,guest_sections=checked,shader_images_preserved=True,guest_rewrite=False,game_shader_recompile=False,native_host_relinked=True,output_4k="Metal drawable/upscale, not internal 3D",fps_120="experimental native target",adaptive_output=True,performance_revision=4,fx_intermediate_budget=1440,framegen_60_to_120_experimental=True,native_clock_audit=True,device_validation=False)
    if anvil_plan: report.update(anvil_native_period=anvil_plan,performance_revision=7,native_clock_audit=False,clock_poll_guard="task1_same_site_and_frame_256_reads_200us_60us_sleep",efficiency_defaults={"cut":"auto","pass_split":512,"pass_split_max":1,"yield_backoff":"150:1000","rt_frame":"1"})
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("REPACK_OK",final.name,final.stat().st_size,flush=True)

DRAW_OLD="    CGSize px = CGSizeMake(self.bounds.size.width * l.contentsScale, self.bounds.size.height * l.contentsScale);"
DRAW_NEW="    CGSize px = CGSizeMake(self.bounds.size.width * l.contentsScale, self.bounds.size.height * l.contentsScale);\n    // A real supersampled present target, not a change to the guest's render targets.\n    // Keep TV limits and the view's aspect ratio; default is the native screen drawable.\n    const char *res = getenv(\"DM_ROGUE_OUTPUT\");\n    if (self.maxPixelWidth == 0 && res && self.bounds.size.width > 0 && self.bounds.size.height > 0) {\n        int h = atoi(res);\n        if (h == 480 || h == 720 || h == 1080 || h == 1440 || h == 2160) {\n            CGFloat aspect = self.bounds.size.width / self.bounds.size.height;\n            CGFloat maxW = h * (16.0 / 9.0);\n            CGFloat w = MIN(maxW, h * aspect);\n            px = CGSizeMake(round(w), round(w / aspect));\n        }\n    }\n    if (!CGSizeEqualToSize(l.drawableSize, px)) fprintf(stderr, \"Rogue2iOS: present drawable %.0fx%.0f (guest render resolution unchanged)\\n\", px.width, px.height);"
if __name__=="__main__": main()
