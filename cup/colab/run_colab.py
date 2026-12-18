from pathlib import Path
import os,subprocess,sys
from google.colab import auth
import google.auth
from googleapiclient.discovery import build
from ingest_publish import ingest,publish,C
from prepare_linux import run
root=Path("/content/cup");root.mkdir(exist_ok=True)
engine=root/"engine";work=root/"work"
if not (engine/".git").is_dir():
    subprocess.run(["git","init",str(engine)],check=True)
subprocess.run(["git","-C",str(engine),"fetch","--depth","1",C["engine_repo"],C["engine_pin"]],check=True)
subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
keys=Path("/content/prod.keys")
if not keys.is_file():
    from google.colab import files
    uploaded=files.upload()
    if "prod.keys" not in uploaded:raise RuntimeError("Supply your own prod.keys")
    keys.write_bytes(uploaded["prod.keys"]);keys.chmod(0o600)
    uploaded.clear()
auth.authenticate_user()
cred,_=google.auth.default(scopes=["https://www.googleapis.com/auth/drive"])
api=build("drive","v3",credentials=cred,cache_discovery=False)
source=ingest(api,cred,root)
run(engine,source,keys,work)
publish(api,work)
