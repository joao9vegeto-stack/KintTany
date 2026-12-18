"""Allow verified assets in project's direct folder or pipelines subfolder."""
def verify_location(api,meta,item,root,key):
    if meta.get("trashed") or meta.get("id")!=item["id"] or int(meta.get("size",0))!=int(item["size"]) or meta.get("md5Checksum")!=item["md5"]:
        raise RuntimeError("Drive content identity mismatch: "+key)
    parents=meta.get("parents",[])
    if root in parents:
        print("Drive verified:",key,"project root",flush=True)
        return
    for parent in parents:
        folder=api.files().get(fileId=parent,fields="id,name,mimeType,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
        if not folder.get("trashed") and folder.get("mimeType")=="application/vnd.google-apps.folder" and folder.get("name")=="pipelines" and root in folder.get("parents",[]):
            print("Drive verified:",key,"project pipelines subfolder",flush=True)
            return
    raise RuntimeError("Drive asset outside verified project folders: "+key+"; parents="+repr(parents))

if __name__=="__main__":
    from types import SimpleNamespace
    folder={"name":"pipelines","mimeType":"application/vnd.google-apps.folder","parents":["root"]}
    api=SimpleNamespace(files=lambda:SimpleNamespace(get=lambda **kw:SimpleNamespace(execute=lambda **kw:folder)))
    item={"id":"asset","size":20,"md5":"hash"}
    meta={"id":"asset","size":"20","md5Checksum":"hash","parents":["pipelines"]}
    verify_location(api,meta,item,"root","work")
    verify_location(api,{**meta,"parents":["root"]},item,"root","romfs")
    for bad in ({**meta,"size":"21"},{**meta,"md5Checksum":"bad"},{**meta,"trashed":True}):
        try:verify_location(api,bad,item,"root","work")
        except RuntimeError:pass
        else:raise AssertionError("invalid asset accepted")
    folder["parents"]=["unrelated"]
    try:verify_location(api,meta,item,"root","work")
    except RuntimeError:pass
    else:raise AssertionError("unrelated folder accepted")
    print("Drive location regression checks passed")
