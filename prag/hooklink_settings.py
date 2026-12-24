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
    data=json.dumps({"settings":[row,aa,audit]},ensure_ascii=False,separators=(",",":"))
    old="    let model = LauncherModel(file.settings)"
    new='    let pragMapping = Data(#"'+data+'"#.utf8)\n    var pragSettings = file.settings\n    if !pragSettings.contains(where: { $0.env == "DM_HL_PAD_SWAP" }), let extra = try? JSONDecoder().decode(SettingsFile.self, from: pragMapping) {\n        pragSettings.append(contentsOf: extra.settings)\n    }\n    let model = LauncherModel(pragSettings)'
    a=swift.read_text()
    if a.count(old)!=1: raise RuntimeError("HookLink settings: launcher anchor mismatch")
    anchor='    const char *e = getenv("DM_PAD_MERGE"); g_merge = e && atoi(e);'
    replacement='    const char *swap = getenv("DM_HL_PAD_SWAP");\n    if (swap && *swap) {\n        if (!strcmp(swap, "1")) pad_map_parse(&g_padmap, "A=B,B=A");\n        else if (!strcmp(swap, "2")) pad_map_parse(&g_padmap, "X=Y,Y=X");\n        else if (!strcmp(swap, "3")) pad_map_parse(&g_padmap, "A=B,B=A,X=Y,Y=X");\n    }\n'+anchor
    b=pad.read_text()
    if b.count(anchor)!=1:raise RuntimeError("HookLink settings: pad mapping anchor mismatch")
    swift.write_text(a.replace(old,new,1))
    pad.write_text(b.replace(anchor,replacement,1))
    print("HookLink physical A/B and X/Y settings ported (startup)",flush=True)
