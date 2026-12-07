"""Xenoblade Chronicles X: Definitive Edition per-game settings: every option maps to a supported NXNative variable."""
def configure_launcher(data):
    if data.get("game", "").upper() != "0100453019AA8000":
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
    replaced = {"DM_FPS", "DM_PAD_MAP", *(r["env"] for r in additions)}
    data["settings"] = [r for r in rows if r.get("env") not in replaced] + additions
    return data
