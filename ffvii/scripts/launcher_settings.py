"""Crisis Core: Final Fantasy VII Reunion per-game settings: every option maps to a supported NXNative variable."""
def configure_launcher(data, metal4_ready=False):
    if data.get("game", "").upper() != "01004BC0166CC000":
        raise ValueError("Wrong launcher title")
    rows = data.get("settings")
    if not isinstance(rows, list):
        raise ValueError("Invalid launcher")
    def choice(env, label, default, options, note, section="Performance"):
        return {"env":env,"kind":"choice","section":section,"label":label,"note":note,"default":default,"options":options,"level":"basic"}
    additions = [
        choice("DM_FPS_TARGET","Taxa de quadros","30",[["30","30 FPS"],["60","60 FPS"]],
               "30/60 FPS: limite solicitado ao runtime; a taxa real depende do jogo e da carga gráfica.", "Game"),
    ]
    additions.extend([
        choice("DM_FFVII_RENDER_PERCENT","Resolução 3D interna","original",
               [["original","Original dinâmica (padrão)"],["auto","Adaptativa 612p–1080p (experimental)"],["66.666664","480p — desempenho"],["75","540p"],["85","612p"],["100","720p fixo"],["112.5","810p — experimental"],["125","900p — experimental"],["150","1080p — experimental"]],
               "Escala real da Unreal. Adaptativa procura a maior qualidade dentro do orçamento da GPU; pode reduzir até 612p. Original mantém a dinâmica do jogo. Reinicie o jogo; modos acima de 720p são experimentais.", "Game"),
        choice("DM_PRESENT_UPSCALE","Upscaling da imagem","off",
               [["off","Original / bilinear"],["metalfx","MetalFX espacial"]],
               "Melhora a ampliação da imagem quando a saída é maior que o buffer do jogo; não altera a resolução 3D. Reinicie o jogo.", "Game"),
    ])
    additions.append(choice("DM_PSO_PREPARE","Preparar pipelines","1",[["1","Antes de jogar"],["0","Em segundo plano"]],
               "Prepara a lista de pipelines conhecida antes do primeiro quadro; mantém o cache do aparelho."))
    if metal4_ready:
        additions.append(choice("DM_PSO_MTL4","Pipelines Metal 4","1",[["1","Híbrido e cache persistente"],["0","Metal tradicional"]],
               "Usa as variantes pulling presentes na IPA; volte ao Metal tradicional se houver regressão."))
    replaced = {"DM_FPS", "DM_PAD_MAP", *(r["env"] for r in additions)}
    data["settings"] = [r for r in rows if r.get("env") not in replaced] + additions
    return data

def graphics_settings():
    # All switches are implemented in the pinned NXNative nvn_mtl.m.
    def choice(env,label,default,options,note):
        return {"env":env,"kind":"choice","section":"Performance","label":label,"note":note,"default":default,"options":options,"level":"basic"}
    return [
        choice("DM_NVN_FB_TILE","Leitura do render target","0",[["0","Snapshot (compatibilidade)"],["1","Tile (original)"]],
               "Evita leitura direta do tile Metal; usa cópias do render target. Reinicie o jogo."),
        choice("DM_NVN_FB_SNAP","Atualização do snapshot","all",[["all","A cada draw"],["1","Reutilizar até barreira"]],
               "Modo conservador para diagnosticar composição preta. Pode aumentar o custo de GPU. Reinicie o jogo."),
        choice("DM_NVN_DISPATCH_BARRIER","Sincronização compute","full",[["full","Completa"],["game","Original"]],
               "Ordena os dispatches para evitar ler resultados incompletos. Reinicie o jogo."),
        choice("DM_NVN_LAZY_CLEAR","Limpeza dos render targets","0",[["0","Imediata"],["1","Otimizada"]],
               "Desativa adiamento de clears, para isolar problemas de composição. Reinicie o jogo."),
        choice("DM_NVN_ENC_THREAD","Codificação Metal","1",[["1","Paralela"],["0","Síncrona"]],
               "Alternativa de diagnóstico para comandos Metal fora de ordem. Reinicie o jogo."),
    ]

def configure_graphics_repack(data):
    if data.get("game","").upper()!="01004BC0166CC000": raise ValueError("Wrong launcher title")
    rows=data.get("settings")
    if not isinstance(rows,list): raise ValueError("Invalid launcher")
    new=graphics_settings()
    replaced={r["env"] for r in new}
    data["settings"]=[r for r in rows if r.get("env") not in replaced]+new
    if len({r["env"] for r in data["settings"]})!=len(data["settings"]): raise ValueError("duplicate launcher setting")
    return data
