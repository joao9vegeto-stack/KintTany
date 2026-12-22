from pathlib import Path
import os,subprocess,sys,json
from google.colab import auth
import google.auth
from googleapiclient.discovery import build
from ingest_publish import ingest,publish,restore_ready,C,TARGET
from prepare_linux import run
from progress import stage,say
from source_keys import resolve_keys
root=Path("/content/rogue");root.mkdir(exist_ok=True)
engine=root/"engine";work=root/TARGET/"work";work.parent.mkdir(exist_ok=True)
with stage(1,6,"Autenticar Google Drive"):
    if os.environ.get('ROGUE_COLAB_AUTH')!='1':auth.authenticate_user()
    cred,_=google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
with stage(2,6,"Ingestão compartilhada Super XCI"):
    source=ingest(api,cred,root,json.loads(os.environ.get("ROGUE_SOURCE_URLS","[]")))
with stage(3,6,"Verificar handoff "+TARGET):
    ready=restore_ready(api,source)
if ready:say("CONCLUÍDO · handoff reutilizado")
else:
    with stage(4,6,"Fixar NXNative e localizar chaves próprias"):
        if not (engine/".git").is_dir():subprocess.run(["git","init",str(engine)],check=True)
        subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
        subprocess.run(["git","-C",str(engine),"checkout","--detach","--force","FETCH_HEAD"],check=True)
        keys=resolve_keys(api,cred,root,C["drive_folder_id"])
    with stage(5,6,"Linux: "+TARGET+" · RomFS/AOC, rewrite e shader split"):
        run(engine,source,keys,work)
    with stage(6,6,"Publicar handoff no Drive"):
        publish(api,work)
    say("CONCLUÍDO · 6/6")
