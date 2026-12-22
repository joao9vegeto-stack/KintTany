"""Reuse user's existing local or shared Drive prod.keys, as in Nier2iOS."""
import os
from pathlib import Path
from drive_chunks import download_drive_file
from progress import say

def _files(api,parent):
    items=[];token=None
    while True:
        result=api.files().list(q=f"'{parent}' in parents and trashed=false",fields="nextPageToken,files(id,name,size,md5Checksum,mimeType)",pageSize=1000,pageToken=token,supportsAllDrives=True,includeItemsFromAllDrives=True).execute(num_retries=5)
        items.extend(x for x in result.get("files",[]) if x.get("name","").casefold()=="prod.keys" and x.get("mimeType")!="application/vnd.google-apps.folder")
        token=result.get("nextPageToken")
        if not token:return items

def resolve_keys(api,cred,root,folder):
    root=Path(root);dest=root/"keys"/"prod.keys"
    for p in (dest,Path("/content/prod.keys")):
        if p.is_file() and p.stat().st_size:
            p.chmod(0o600);say("prod.keys local encontrado; sem upload manual")
            return p
    items=_files(api,folder)
    if not items:
        info=api.files().get(fileId=folder,fields="parents",supportsAllDrives=True).execute(num_retries=5)
        for parent in info.get("parents",[]):items.extend(_files(api,parent))
    if len(items)!=1:
        raise RuntimeError("Esperado um prod.keys próprio na pasta rogue ou na pasta compartilhada dos ports; nenhuma janela de upload será aberta. NSPs publicados preservados.")
    item=items[0]
    if not item.get("md5Checksum") or int(item.get("size",0))<=0:
        raise RuntimeError("prod.keys no Drive não possui metadados verificáveis.")
    dest.parent.mkdir(parents=True,exist_ok=True);dest.parent.chmod(0o700)
    say("Reutilizando prod.keys já disponível no Drive compartilhado")
    download_drive_file(api,item,dest,credentials=cred)
    dest.chmod(0o600)
    say("prod.keys disponível localmente; iniciando preparação Linux")
    return dest
