"""Presentation-only correction for XCX DE 2.0.0.
The signed frame-step implementation and all shader assets remain unchanged.
Pinned NXNative hle_nvn.c: DM_FPS_HOLD=off limits kmax to kmin, but
nvn_fstep_next still pays back late steps and respects fixed cutscene holds.
nvn_mtl.m: DM_PRESENT_SNAP=1 enables a two-texture host snapshot ring.
DM_PRESENT_DRAIN=1 drains standing frames after sustained recovery; optional
because this path was not measured on iOS by upstream.
"""
def configure(data):
    if data.get("game","").upper()!="0100453019AA8000": raise ValueError("wrong title")
    rows=data["settings"]
    if not isinstance(rows,list): raise ValueError("invalid settings")
    def choice(env,label,default,options,note):
        return dict(env=env,kind="choice",section="Performance",label=label,default=default,options=options,note=note,level="basic")
    new=[
        choice("DM_FPS_HOLD","Retenção adaptativa de FPS","off",[["off","Desativada (recuperação de 60 FPS)"],["on","Adaptativa (30/20 FPS)"]],"Desativada evita travar a apresentação em 30/20 FPS após atrasos; cutscenes e proteção térmica continuam ativas. Reinicie o jogo."),
        choice("DM_PRESENT_SNAP","Buffer de apresentação","1",[["1","Snapshots (2 buffers)"],["0","Direto (diagnóstico)"]],"Copia cada quadro para uma textura independente antes de exibir; evita reutilização prematura. Reinicie o jogo."),
        choice("DM_PRESENT_DRAIN","Recuperação da fila de quadros","1",[["1","Drenar fila após estabilizar"],["0","Original"]],"Recupera a latência acumulada depois de atrasos. Experimental no iOS; desative se houver regressão. Reinicie o jogo.")
    ]
    keys={r["env"] for r in new}
    keep=[r for r in rows if r.get("env") not in keys]
    if not {"DM_FPS_TARGET","DM_NVN_FB_TILE","DM_NVN_FB_SNAP","DM_NVN_DISPATCH_BARRIER","DM_NVN_LAZY_CLEAR","DM_NVN_ENC_THREAD"}.issubset({r.get("env") for r in keep}):raise ValueError("working settings absent")
    data["settings"]=keep+new
    if len({r["env"] for r in data["settings"]})!=len(data["settings"]):raise ValueError("duplicate settings")
    return data

def selftest():
    original=[dict(env=k,default="preserved") for k in ("DM_FPS_TARGET","DM_NVN_FB_TILE","DM_NVN_FB_SNAP","DM_NVN_DISPATCH_BARRIER","DM_NVN_LAZY_CLEAR","DM_NVN_ENC_THREAD")]
    d=dict(game="0100453019AA8000",settings=original+[dict(env="DM_FPS_HOLD",default="on"),dict(env="DM_PRESENT_SNAP",default="0")])
    configure(d); assert d["settings"][:6]==original
    assert {r["env"]:r["default"] for r in d["settings"][-3:]}=={"DM_FPS_HOLD":"off","DM_PRESENT_SNAP":"1","DM_PRESENT_DRAIN":"1"}
    import copy
    assert configure(copy.deepcopy(d))==d
    print("Presentation settings self-test passed",flush=True)
