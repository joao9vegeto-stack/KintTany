def configure_launcher(data):
    if data.get("game","").upper()!="010052002750A000": raise ValueError("Wrong launcher title")
    rows=data.get("settings")
    if not isinstance(rows,list): raise ValueError("Invalid launcher")
    # Native Shared Shell mapping supports all individual buttons; do not add
    # a competing DM_PAD_MAP env row that can override the user's saved map.
    rows=[r for r in rows if r.get("env") not in ("DM_FPS","DM_FPS_TARGET","DM_PAD_MAP")]
    rows.extend([
      {"env":"DM_FPS_TARGET","kind":"choice","section":"Game","label":"Taxa de quadros","note":"Limite de FPS do runtime; 60 FPS depende do motor do jogo e ainda não foi validado.","default":"30","options":[["30","30 FPS"],["60","60 FPS"]],"level":"basic"},
    ])
    data["settings"]=rows
    return data
