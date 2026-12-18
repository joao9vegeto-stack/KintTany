from pathlib import Path
import os,subprocess,sys
from google.colab import auth
import google.auth
from googleapiclient.discovery import build
from ingest_publish import ingest,publish,restore_ready,C
from prepare_linux import run
from progress import stage,say
root=Path("/content/cup");root.mkdir(exist_ok=True)
engine=root/"engine";work=root/"work"
with stage(1,6,"Autenticar Google Drive"):
    auth.authenticate_user()
    cred,_=google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
with stage(2,6,"Ingestão durável BASE + UPDATE + DLC"):
    source=ingest(api,cred,root,globals().get('SOURCE_LINKS',{}))
with stage(3,6,"Verificar se há handoff completo já publicado"):
    ready=restore_ready(api,source)
if ready:
    say("CONCLUÍDO · 6/6 · handoff reutilizado, sem recompilar")
else:
    with stage(4,6,"Fixar NXNative HEAD e preparar ambiente"):
        if not (engine/".git").is_dir():subprocess.run(["git","init",str(engine)],check=True)
        subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
        subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
        keys=Path("/content/prod.keys")
        if not keys.is_file():
            from google.colab import files
            uploaded=files.upload()
            if "prod.keys" not in uploaded:raise RuntimeError("Supply your own prod.keys")
            keys.write_bytes(uploaded["prod.keys"]);keys.chmod(0o600);uploaded.clear()
    with stage(5,6,"Linux pesado: metadados, RomFS/AOC, rewrite e shader split"):
        run(engine,source,keys,work)
    with stage(6,6,"Publicar resultados validados e handoff no Drive"):
        publish(api,work)
    say("CONCLUÍDO · 6/6 · pronto para os quatro shards Metal")
