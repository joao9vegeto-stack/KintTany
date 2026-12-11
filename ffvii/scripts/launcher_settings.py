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
               [["original","Original dinâmica (padrão)"],["auto","Adaptativa 612p–1080p (refinada)"],["66.666664","480p — desempenho"],["75","540p"],["85","612p"],["100","720p fixo"],["112.5","810p — experimental"],["125","900p — experimental"],["150","1080p — experimental"]],
               "Escala real da Unreal. Adaptativa usa 11 níveis, reduz rapidamente sob carga sustentada e recupera a qualidade com margem de segurança; pode reduzir até 612p. Original mantém a dinâmica do jogo. Reinicie o jogo; modos acima de 720p são experimentais.", "Game"),
        choice("DM_PRESENT_UPSCALE","Upscaling da imagem","off",
               [["off","Original / bilinear"],["metalfx","MetalFX Spatial — tela"],["metalfx4k","MetalFX Spatial 4K UHD — experimental"]],
               "MetalFX Spatial reconstrói a imagem. O modo 4K produz uma textura 3840×2160 antes de reduzi-la para a tela; combine com 30 ou 60 FPS reais. Não altera a resolução 3D; combine com geração de quadros MetalFX 2× para tentar 120 FPS. Pode reduzir desempenho. Reinicie o jogo.", "Game"),
    ])
    additions.extend([
        choice("DM_FRAMEGEN","Geração de quadros MetalFX","0",
               [["0","Desligada — quadros reais"],["1","2× — 30→60 / 60→120 FPS (experimental)"]],
               "Para 4K 120 selecione resolução 3D adaptativa + MetalFX Spatial 4K UHD + 60 FPS + 2×; a escala fixa de 1080p pode saturar a GPU. Interpola quadros de verdade; depende da GPU, cadência e tela de 120 Hz. Pode pausar se houver quedas. Reinicie o jogo.", "Game"),
        choice("DM_NVN_BARRIER","Sincronização de passes Metal","full",
               [["full","Completa (compatibilidade)"],["game","Barreiras do jogo (experimental)"]],
               "Permite sobrepor trabalho de vértices e fragmentos entre passes quando a sincronização NVN permite. Teste isoladamente; volte à completa se notar artefatos."),
        choice("DM_PRESENT_DRAIN","Latência de apresentação","0",
               [["0","Original (padrão)"],["1","Drenar fila estável (experimental)"]],
               "Usa o mecanismo de redução de latência do NXNative após dois segundos de cadência estável. Teste isoladamente; reinicie o jogo."),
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
