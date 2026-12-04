"""Winx per-game settings: every option maps to a supported NXNative variable."""
def configure_launcher(data):
    if data.get("game", "").upper() != "010052002750A000":
        raise ValueError("Wrong launcher title")
    rows = data.get("settings")
    if not isinstance(rows, list):
        raise ValueError("Invalid launcher")
    def choice(env, label, default, options, note, section="Performance"):
        return {"env":env,"kind":"choice","section":section,"label":label,"note":note,"default":default,"options":options,"level":"basic"}
    additions = [
        choice("DM_FPS_TARGET","Taxa de quadros","30",[["30","30 FPS"],["60","60 FPS"]],
               "Limite de apresentação. A velocidade da simulação Unity deve ser validada no iPhone.", "Game"),
        choice("DM_PRESENT_INTERVAL","Cadência de apresentação","display",[["display","Limite de FPS selecionado"],["game","Original do jogo"]],
               "Display aplica 30/60 FPS mesmo sem limitador Unity; Original mantém o intervalo nativo.", "Game"),
        choice("DM_PSO_PREBUILD","Preparação de pipelines","0",[["0","Sob demanda (início rápido)"],["1","Completa antes de jogar"]],
               "Reutiliza o cache. A preparação completa exige pelo menos 5 GiB livres e pode aquecer o aparelho."),
        choice("DM_PSO_PREPARE_THREADS","Trabalhadores de pipelines","2",[["2","2 (menor pressão)"],["4","4"],["6","6"]],
               "Limita a concorrência da etapa de preparação; não altera os shaders."),
        choice("DM_PRESENT_DRAIN","Drenagem da fila","0",[["0","Padrão"],["1","Menor latência (experimental)"]],
               "Testa reduzir quadros acumulados. Desative se houver instabilidade."),
        choice("DM_PRESENT_LATCH","Apresentação de baixa latência","0",[["0","Padrão"],["1","Late latch (experimental)"]],
               "Recurso NXNative ainda não validado neste iPhone; teste junto da drenagem."),
    ]
    replaced = {"DM_FPS", "DM_PAD_MAP", *(r["env"] for r in additions)}
    data["settings"] = [r for r in rows if r.get("env") not in replaced] + additions
    return data
