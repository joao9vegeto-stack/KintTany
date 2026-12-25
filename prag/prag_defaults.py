"""Device-log-driven launcher defaults and one-time migration. No saves or ROMFS touched."""
import json
from pathlib import Path
DEFAULTS=json.loads("{\"DM_HDR\":\"0\",\"DM_FRAMEGEN\":\"0\",\"DM_PRESENT_UPSCALE\":\"off\",\"DM_OPMODE\":\"1\",\"DM_DISPLAY_RES\":\"1080\",\"DM_PRAG_DRS\":\"0\",\"DM_PRAG_EDGE_AA\":\"0\",\"DM_PRAG_AA_AUDIT\":\"0\",\"DM_PRAG_JITTERED_MV\":\"0\",\"DM_PRAG_FG_GUARD\":\"1\",\"DM_FRAMEGEN_SCALE\":\"0.75\",\"DM_PSO_MTL4\":\"1\",\"DM_PSO_PREBUILD\":\"0\",\"DM_PSO_WARM_MAX\":\"0\",\"DM_NVN_ENC_THREAD\":\"1\",\"DM_PRESENT_SNAP\":\"0\",\"DM_SHOW_FPS\":\"1\",\"DM_METAL_HUD\":\"0\"}")
HIDDEN=json.loads("[\"DM_PRAG_AA_AUDIT\",\"DM_PRAG_JITTERED_MV\",\"DM_PRAG_FG_GUARD\",\"DM_FRAMEGEN_SCALE\",\"DM_PSO_MTL4\",\"DM_PSO_PREBUILD\",\"DM_PSO_WARM_MAX\",\"DM_NVN_ENC_THREAD\",\"DM_PRESENT_SNAP\",\"DM_METAL_HUD\",\"DM_PRESENT_UPSCALE\",\"DM_OPMODE\"]")
ROWS=json.loads("[{\"env\":\"DM_DISPLAY_RES\",\"kind\":\"choice\",\"label\":\"Resolução de saída solicitada\",\"note\":\"Solicitação NVN/VI: o Pragmata manteve 1080p mesmo com 720p selecionado. Pode ignorar esta opção. Não altera à força os alvos do jogo.\",\"default\":\"1080\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"auto\",\"Automática\"],[\"720\",\"HD — 1280 × 720\"],[\"1080\",\"Full HD — 1920 × 1080\"],[\"1440\",\"2K — 2560 × 1440\"],[\"2160\",\"4K — 3840 × 2160\"]]},{\"env\":\"DM_PRAG_DRS\",\"kind\":\"choice\",\"label\":\"Resolução interna (3D)\",\"note\":\"Recomendação ao jogo via NVN2, antes da reconstrução MetalFX. O log informa a resolução efetiva. O jogo pode ignorar a solicitação ou limitar ao tamanho de saída. Reinicie após alterar.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"Original — recomendada\"],[\"480\",\"SD — 480p\"],[\"540\",\"540p — desempenho\"],[\"720\",\"HD — 720p\"],[\"810\",\"810p — qualidade\"],[\"1080\",\"Full HD — 1080p\"],[\"1440\",\"2K — 1440p\"],[\"2160\",\"4K — 2160p\"],[\"30\",\"Adaptativa — meta 30 FPS\"],[\"60\",\"Adaptativa — meta 60 FPS\"]]},{\"env\":\"DM_HDR\",\"kind\":\"choice\",\"label\":\"Imagem / HDR\",\"note\":\"SDR é o padrão para evitar o escurecimento observado. HDR original é opcional e depende da margem luminosa do iPhone; não use para tentar aumentar FPS.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"SDR — recomendado\"],[\"2\",\"HDR original (experimental)\"]]},{\"env\":\"DM_FRAMEGEN\",\"kind\":\"toggle\",\"label\":\"Geração de quadros (FrameGen)\",\"note\":\"Opcional. Use apenas com base próxima de 30 FPS reais. Não aumenta FPS nativos; pode adicionar atraso e custo de GPU.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\"},{\"env\":\"DM_PRAG_EDGE_AA\",\"kind\":\"choice\",\"label\":\"Suavização de bordas\",\"note\":\"Filtro espacial opcional: pode reduzir serrilhado, mas tem custo de GPU e pode suavizar detalhes. Não altera resolução interna.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"Original — recomendado\"],[\"1\",\"Suave\"],[\"2\",\"Forte\"]]}]")
DEFAULTS["DM_PRAG_BRIGHTNESS"]="1"
ROWS.append(json.loads("{\"env\":\"DM_PRAG_BRIGHTNESS\",\"kind\":\"choice\",\"label\":\"Luminosidade da imagem (SDR)\",\"note\":\"Ajusta os tons médios na apresentação, sem alterar o brilho físico do iPhone nem a iluminação original do jogo. Não atua no HDR.\",\"default\":\"1\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"Original\"],[\"1\",\"Clara — recomendado\"],[\"2\",\"Mais clara\"]]}"))
# Replace ineffective resolution UI with actual drawable tiers and genuine SDK modes.
HIDDEN.remove("DM_OPMODE")
HIDDEN.remove("DM_PRESENT_UPSCALE")
HIDDEN.append("DM_PRAG_DRS")
DEFAULTS["DM_GFX_SCALE"]="0"
NEW_ROWS=json.loads("[{\"env\":\"DM_DISPLAY_RES\",\"kind\":\"choice\",\"label\":\"Resolução de apresentação\",\"note\":\"Tamanho real da textura final Metal, não a resolução 3D. 2K e 4K são imagem ampliada quando o jogo produz 1080p. Reinicie para aplicar. A tela física tem resolução própria.\",\"default\":\"1080\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"auto\",\"Automática — tela\"],[\"480\",\"SD — 854 × 480\"],[\"720\",\"HD — 1280 × 720\"],[\"1080\",\"Full HD — 1920 × 1080\"],[\"1440\",\"2K — 2560 × 1440\"],[\"2160\",\"4K — 3840 × 2160\"]]},{\"env\":\"DM_OPMODE\",\"kind\":\"choice\",\"label\":\"Perfil original do jogo (3D)\",\"note\":\"Modo TV ou portátil do Switch 2. Pode alterar os alvos internos, conforme o RE Engine; resolução efetiva registrada no log.\",\"default\":\"1\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"1\",\"TV — original\"],[\"0\",\"Portátil — desempenho\"]]},{\"env\":\"DM_GFX_SCALE\",\"kind\":\"choice\",\"label\":\"Escala 3D do Switch 2 (experimental)\",\"note\":\"Níveis de orçamento gráfico do SDK, como no GameChat. O jogo pode escolher outra resolução; o log confirma consulta e tamanho efetivo. Não é um seletor de pixels garantidos.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"Original\"],[\"1\",\"Reduzida\"],[\"2\",\"Mínima\"]]},{\"env\":\"DM_PRESENT_UPSCALE\",\"kind\":\"choice\",\"label\":\"Filtro de ampliação da imagem\",\"note\":\"MetalFX espacial opcional para saídas maiores que a imagem do jogo. Não muda a resolução 3D e pode custar desempenho.\",\"default\":\"off\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"off\",\"Padrão — menor custo\"],[\"metalfx\",\"MetalFX espacial — qualidade\"]]}]")
ROWS=[r for r in ROWS if r["env"] not in {x["env"] for x in NEW_ROWS}]+NEW_ROWS
# Runtime adaptation replaces the ignored DLSS recommendation.
DEFAULTS.update({"DM_PRAG_ADAPT":"30","DM_GFX_SCALE":"1","DM_DISPLAY_RES":"720","DM_PRESENT_LINK":"1"})
HIDDEN.remove("DM_FRAMEGEN_SCALE")
HIDDEN.remove("DM_PRESENT_SNAP")
ADAPT_ROWS=json.loads("[{\"env\":\"DM_PRAG_ADAPT\",\"kind\":\"choice\",\"label\":\"Resolução 3D adaptativa\",\"note\":\"Solicita ao RE Engine níveis 0–2 por notificação do SDK, conforme tempo da GPU. Meta não é limite nem garantia de FPS. Se o jogo não aceitar mudanças em execução, permanece no nível inicial.\",\"default\":\"30\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"0\",\"Desativada — escala manual\"],[\"30\",\"Adaptativa — meta 30 FPS\"],[\"60\",\"Adaptativa — meta 60 FPS\"]]},{\"env\":\"DM_GFX_SCALE\",\"kind\":\"choice\",\"label\":\"Escala 3D manual\",\"note\":\"Original, reduzida (432p confirmados em TV) ou mínima. Só usada com adaptativa desativada.\",\"default\":\"1\",\"section\":\"Game\",\"level\":\"basic\",\"needs\":\"DM_PRAG_ADAPT=0\",\"options\":[[\"0\",\"Original\"],[\"1\",\"Reduzida\"],[\"2\",\"Mínima\"]]},{\"env\":\"DM_FRAMEGEN_SCALE\",\"kind\":\"choice\",\"label\":\"FrameGen: escala dos quadros\",\"note\":\"Escala dos snapshots reais e sintéticos; não altera os alvos 3D. Só quando FrameGen está ligado.\",\"default\":\"0.75\",\"section\":\"Game\",\"level\":\"basic\",\"needs\":\"DM_FRAMEGEN=1\",\"options\":[[\"1\",\"100% — qualidade\"],[\"0.85\",\"85% — equilibrado\"],[\"0.75\",\"75% — desempenho\"]]},{\"env\":\"DM_PRESENT_LINK\",\"kind\":\"choice\",\"label\":\"Sincronização de apresentação\",\"note\":\"60 Hz padrão ou link de 120 Hz para oportunidades de apresentação a cada 8,33 ms. Não desbloqueia FPS nativos.\",\"default\":\"1\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"1\",\"60 Hz — padrão\"],[\"2\",\"120 Hz — ProMotion\"]]},{\"env\":\"DM_PRESENT_SNAP\",\"kind\":\"toggle\",\"label\":\"Buffer de quadros\",\"note\":\"Copia quadros para uma fila independente. Pode suavizar a apresentação ou aumentar memória e atraso. Padrão desativado.\",\"default\":\"0\",\"section\":\"Game\",\"level\":\"basic\"}]")
ROWS=[r for r in ROWS if r["env"] not in {x["env"] for x in ADAPT_ROWS}]+ADAPT_ROWS
# The output tier default is updated by patch_config without overriding existing choices.
# Restore real user controls: not merely visible, also honor saved preferences.
for key in ["DM_PSO_MTL4","DM_PSO_PREBUILD","DM_PSO_WARM_MAX","DM_NVN_ENC_THREAD","DM_METAL_HUD","DM_PRAG_FG_GUARD","DM_PRAG_AA_AUDIT","DM_PRAG_JITTERED_MV"]:
    HIDDEN.remove(key)
DEFAULTS.update({"DM_PRESENT_LINK":"2","DM_PRESENT_LATENCY":"0","DM_PRESENT_FIFO":"1"})
ADVANCED_ROWS=json.loads("[{\"env\":\"DM_PSO_MTL4\",\"kind\":\"toggle\",\"label\":\"Pipelines Metal 4\",\"note\":\"Ativado usa bases Metal 4 e arquivo de pipelines. Desativado usa MTLDevice; pode aumentar compilações durante o jogo. Reinicie.\",\"default\":\"1\",\"section\":\"Performance\",\"level\":\"advanced\"},{\"env\":\"DM_PSO_PREBUILD\",\"kind\":\"toggle\",\"label\":\"Pré-compilação de pipelines\",\"note\":\"Prepara pipelines adicionais no início quando Metal 4 está ativo; pode aumentar tempo e memória. O prewarm do manifesto continua mesmo desligado.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\",\"needs\":\"DM_PSO_MTL4=1\"},{\"env\":\"DM_PSO_WARM_MAX\",\"kind\":\"choice\",\"label\":\"Limite de shaders no início\",\"note\":\"Limita linhas de prewarm; sem limite ainda respeita a proteção de memória do iOS. Menos linhas podem causar travamentos durante o jogo.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\",\"options\":[[\"0\",\"Sem limite (proteção de RAM ativa)\"],[\"3000\",\"3000\"],[\"6000\",\"6000\"],[\"12000\",\"12000\"],[\"20000\",\"20000\"],[\"30000\",\"30000\"]]},{\"env\":\"DM_NVN_ENC_THREAD\",\"kind\":\"toggle\",\"label\":\"Thread dedicada de Metal\",\"note\":\"Separa a codificação dos comandos gráficos da thread de tradução. Padrão ativado.\",\"default\":\"1\",\"section\":\"Performance\",\"level\":\"advanced\"},{\"env\":\"DM_METAL_HUD\",\"kind\":\"toggle\",\"label\":\"HUD de desempenho do Metal\",\"note\":\"Exibe métricas adicionais do Metal para diagnóstico. Não melhora o FPS.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\"},{\"env\":\"DM_PRAG_FG_GUARD\",\"kind\":\"toggle\",\"label\":\"Proteção térmica do FrameGen\",\"note\":\"Suspende interpolação em calor sério ou economia de energia. Recomendado manter ligado.\",\"default\":\"1\",\"section\":\"Performance\",\"level\":\"advanced\",\"needs\":\"DM_FRAMEGEN=1\"},{\"env\":\"DM_PRAG_AA_AUDIT\",\"kind\":\"toggle\",\"label\":\"Diagnóstico MetalFX\",\"note\":\"Registra detalhes de reconstrução temporal. Use só ao investigar defeitos.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\"},{\"env\":\"DM_PRAG_JITTERED_MV\",\"kind\":\"toggle\",\"label\":\"Vetores com jitter (experimental)\",\"note\":\"Altera a interpretação dos vetores de movimento do MetalFX. Padrão desativado.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\"},{\"env\":\"DM_PRESENT_LATENCY\",\"kind\":\"choice\",\"label\":\"Latência da apresentação\",\"note\":\"Automática usa a política original. 1 ou 2 ajusta a antecedência do display link; não altera a simulação.\",\"default\":\"0\",\"section\":\"Performance\",\"level\":\"advanced\",\"options\":[[\"0\",\"Automática\"],[\"1\",\"1 — menor antecedência\"],[\"2\",\"2 — maior antecedência\"]]},{\"env\":\"DM_PRESENT_FIFO\",\"kind\":\"choice\",\"label\":\"Ordem dos quadros\",\"note\":\"Em ordem mantém a sequência; mais recente pode reduzir atraso descartando quadros intermediários. Não gera quadros.\",\"default\":\"1\",\"section\":\"Performance\",\"level\":\"advanced\",\"options\":[[\"1\",\"Em ordem (padrão)\"],[\"0\",\"Mais recente\"]]},{\"env\":\"DM_PRESENT_LINK\",\"kind\":\"choice\",\"label\":\"Sincronização de apresentação\",\"note\":\"120 Hz oferece oportunidades a cada 8,33 ms em ProMotion; 60 Hz mantém a política anterior. Direta usa a fila de apresentação sem display link. Não altera o FPS nativo.\",\"default\":\"2\",\"section\":\"Game\",\"level\":\"basic\",\"options\":[[\"2\",\"120 Hz — ProMotion\"],[\"1\",\"60 Hz — compatibilidade\"],[\"0\",\"Direta — experimental\"]]}]")
ROWS=[r for r in ROWS if r["env"] not in {x["env"] for x in ADVANCED_ROWS}]+ADVANCED_ROWS
def patch_config(path):
    obj=json.loads(path.read_text())
    rows=obj["settings"]
    assert len({r["env"] for r in rows})==len(rows),"Duplicate launcher variables"
    table={r["env"]:r for r in rows}
    for r in ROWS: table[r["env"]]=r
    for k,v in DEFAULTS.items():
        if k not in table: continue  # custom host rows appended by hooklink_settings.py
        row=table[k]
        if row["kind"]=="choice" and v not in [x[0] for x in row["options"]]:raise ValueError("Default not supported: "+k)
        if row["kind"]=="toggle" and v not in (row.get("on","1"),row.get("off","0")):raise ValueError("Invalid toggle "+k)
        row["default"]=v
    obj["settings"]=list(table.values())
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n")
    return {r["env"]:r["default"] for r in obj["settings"] if r["env"] in DEFAULTS}

def apply(engine,once):
    path=engine/"dm/ios/Sources/LauncherSettings.swift"
    s=path.read_text()
    a="        for s in settings {\n            if fixed.contains(s.env), let v = env[s.env] {"
    # Reset only obsolete graphics preferences once; leave controller, saves and explicit env overrides untouched.
    b="""        let pragInternal: Set<String> = ["DM_PRAG_DRS"]
        // Upgrade the old default link once; respect explicit environment overrides.
        if !ignoreSaved && !defaults.bool(forKey: "prag.pacing.defaults.v2") {
            if !fixed.contains("DM_PRESENT_LINK") && defaults.string(forKey: "launcher.DM_PRESENT_LINK") == "1" {
                defaults.removeObject(forKey: "launcher.DM_PRESENT_LINK")
            }
            defaults.set(true, forKey: "prag.pacing.defaults.v2")
        }
        let pragMigrated = "prag.graphics.defaults.v1"
        if !ignoreSaved && !defaults.bool(forKey: pragMigrated) {
            for key in ["DM_HDR","DM_FRAMEGEN","DM_PRESENT_UPSCALE","DM_OPMODE","DM_DISPLAY_RES","DM_PRAG_DRS","DM_PRAG_EDGE_AA","DM_PRAG_AA_AUDIT","DM_PRAG_JITTERED_MV","DM_PRAG_FG_GUARD","DM_FRAMEGEN_SCALE","DM_PSO_MTL4","DM_PSO_PREBUILD","DM_PSO_WARM_MAX","DM_NVN_ENC_THREAD","DM_PRESENT_SNAP","DM_SHOW_FPS","DM_METAL_HUD"] where !fixed.contains(key) {
                defaults.removeObject(forKey: "launcher." + key)
            }
            defaults.set(true, forKey: pragMigrated)
            fputs("launcher: Pragmata graphics defaults migrated; saves and controls untouched\\n", stderr)
        }
        for s in settings {
            if pragInternal.contains(s.env) && !fixed.contains(s.env) {
                values[s.env] = s.def
                continue
            }
            if fixed.contains(s.env), let v = env[s.env] {"""
    s=once(s,a,b)
    a="    func visible(_ s: Setting) -> Bool {"
    s=once(s,a,a+'\n        if '+json.dumps(HIDDEN)+'.contains(s.env) { return false }')
    path.write_text(s)
    # New basic rows use the ordinary launcher UI, with validated defaults.
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/"launcher.json"
        p.write_text(json.dumps({"settings":[{"env":"DM_HDR","kind":"choice","options":[["2","old"]],"default":"2"},{"env":"DM_PSO_MTL4","kind":"toggle","default":"0"},{"env":"DM_LANG","kind":"choice","default":"pt-BR","options":[["pt-BR","PT"]]}]}))
        checked=patch_config(p)
        assert checked["DM_HDR"]=="0" and checked["DM_FRAMEGEN"]=="0" and checked["DM_DISPLAY_RES"]=="720"
        r={a["env"]:a for a in json.loads(p.read_text())["settings"]}
        assert r["DM_LANG"]["default"]=="pt-BR" and r["DM_PRAG_DRS"]["default"]=="0"
        assert r['DM_PRAG_BRIGHTNESS']['default']=='1'
        assert r['DM_GFX_SCALE']['default']=='1' and r['DM_OPMODE']['default']=='1'
        assert [x[0] for x in r['DM_DISPLAY_RES']['options']]==['auto','480','720','1080','1440','2160']
        assert r['DM_PRAG_ADAPT']['default']=='30' and r['DM_PRESENT_LINK']['default']=='2'
        assert len(r)==24
        for key in ["DM_PSO_MTL4","DM_PSO_PREBUILD","DM_PSO_WARM_MAX","DM_NVN_ENC_THREAD","DM_METAL_HUD","DM_PRAG_FG_GUARD","DM_PRAG_AA_AUDIT","DM_PRAG_JITTERED_MV"]:
            assert key in r and key not in HIDDEN and key in DEFAULTS
        assert r["DM_PSO_PREBUILD"]["needs"]=="DM_PSO_MTL4=1"
        assert r["DM_PRESENT_LATENCY"]["default"]=="0" and r["DM_PRESENT_FIFO"]["default"]=="1"
        assert HIDDEN==["DM_PRAG_DRS"]
        assert patch_config(p)==checked
    print("[prag-defaults] launcher defaults / migration source anchors / idempotence PASS",flush=True)
