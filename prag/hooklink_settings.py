"""Port the HookLink physical AB/XY option using nxnative's current pad-map API."""
from pathlib import Path
import json
def apply(engine):
    engine=Path(engine)
    swift=engine/"dm/ios/Sources/Launcher.swift"
    pad=engine/"dm/ios/Sources/DmGamepad.m"
    row={"env":"DM_HL_PAD_SWAP","kind":"choice","label":"Gamepad: mapear A/B e X/Y","note":"Somente controles físicos. Aplicado ao iniciar o jogo.","default":"0","section":"Controls","options":[["0","Original"],["1","Inverter A/B"],["2","Inverter X/Y"],["3","Inverter A/B e X/Y"]]}
    aa={"env":"DM_PRAG_EDGE_AA","kind":"choice","label":"Suavização de bordas (espacial)","note":"Filtro final opcional. Pode suavizar detalhes e texto; não altera resolução interna ou MetalFX temporal. Desativado preserva a imagem original.","default":"0","section":"Graphics","options":[["0","Desativado"],["1","Suave"],["2","Forte"]]}
    audit={"env":"DM_PRAG_AA_AUDIT","kind":"choice","label":"Diagnóstico MetalFX","note":"Registra resolução interna, jitter, movimento e reinícios do histórico. Use apenas para diagnóstico.","default":"0","section":"Graphics","options":[["0","Desativado"],["1","Ativado"]]}
    guard={"env":"DM_PRAG_FG_GUARD","kind":"choice","label":"FrameGen: proteção térmica","note":"Pausa quadros sintéticos quando o iPhone está em estado térmico sério ou economia de energia; mantém quadros reais. Retoma após recuperação.","default":"1","section":"Graphics","options":[["1","Automática"],["0","Desativada"]]}
    scale={"env":"DM_FRAMEGEN_SCALE","kind":"choice","label":"FrameGen: resolução do interpolador","note":"Afeta somente a etapa de interpolação, não a resolução interna do jogo. Reduzir pode suavizar a imagem.","default":"0.75","section":"Graphics","options":[["1","100% — qualidade"],["0.85","85% — equilibrado"],["0.75","75% — desempenho"]]}
    jitter={"env":"DM_PRAG_JITTERED_MV","kind":"choice","label":"MetalFX: vetores com jitter (experimental)","note":"Compare estabilidade temporal. O padrão mantém a convenção original.","default":"0","section":"Graphics","options":[["0","Original"],["1","Compensar jitter nos vetores"]]}
    drs={"env":"DM_PRAG_DRS","kind":"choice","label":"Resolução interna (3D)","note":"Recomendação ao jogo via NVN2, antes da reconstrução MetalFX. O log informa a resolução efetiva. O jogo pode ignorar a solicitação ou limitar ao tamanho de saída. Reinicie após alterar.","default":"0","section":"Game","level":"basic","options":[["0","Original — recomendada"],["480","SD — 480p"],["540","540p — desempenho"],["720","HD — 720p"],["810","810p — qualidade"],["1080","Full HD — 1080p"],["1440","2K — 1440p"],["2160","4K — 2160p"],["30","Adaptativa — meta 30 FPS"],["60","Adaptativa — meta 60 FPS"]]}
    data=json.dumps({"settings":[row,aa,audit,guard,scale,jitter,drs]},ensure_ascii=False,separators=(",",":"))
    old="    let model = LauncherModel(file.settings)"
    new='    let pragMapping = Data(#"'+data+'"#.utf8)\n    var pragSettings = file.settings\n    if let extra = try? JSONDecoder().decode(SettingsFile.self, from: pragMapping) {\n        for row in extra.settings where !pragSettings.contains(where: { $0.env == row.env }) { pragSettings.append(row) }\n    }\n    let model = LauncherModel(pragSettings)'
    a=swift.read_text()
    if a.count(old)!=1: raise RuntimeError("HookLink settings: launcher anchor mismatch")
    anchor='    const char *e = getenv("DM_PAD_MERGE"); g_merge = e && atoi(e);'
    replacement='    const char *swap = getenv("DM_HL_PAD_SWAP");\n    if (swap && *swap) {\n        if (!strcmp(swap, "1")) pad_map_parse(&g_padmap, "A=B,B=A");\n        else if (!strcmp(swap, "2")) pad_map_parse(&g_padmap, "X=Y,Y=X");\n        else if (!strcmp(swap, "3")) pad_map_parse(&g_padmap, "A=B,B=A,X=Y,Y=X");\n    }\n'+anchor
    b=pad.read_text()
    if b.count(anchor)!=1:raise RuntimeError("HookLink settings: pad mapping anchor mismatch")
    swift.write_text(a.replace(old,new,1))
    pad.write_text(b.replace(anchor,replacement,1))
    print("HookLink physical A/B and X/Y settings ported (startup)",flush=True)
