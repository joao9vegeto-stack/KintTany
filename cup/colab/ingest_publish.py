"""Import own local archives from the cup folder; verified content-addressed outputs."""
import hashlib,json,os,shutil,subprocess,sys,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from drive_chunks import download_drive_file
from googleapiclient.http import MediaFileUpload
C=json.loads((ROOT/"config.json").read_text())
def digest(p,kind="sha256"):
    with p.open("rb") as f:return hashlib.file_digest(f,kind).hexdigest()
def children(api):
    result=[]; token=None
    while True:
        r=api.files().list(q="'"+C["drive_folder_id"]+"' in parents and trashed=false",fields="nextPageToken,files(id,name,size,md5Checksum,parents)",pageToken=token,page_size=1000,supportsAllDrives=True,includeItemsFromAllDrives=True).execute()
        result.extend(r["files"]);token=r.get("nextPageToken")
        if not token:return result
def upload(api,p,name):
    sha,md5=digest(p),digest(p,"md5")
    hits=[x for x in children(api) if x["name"]==name]
    if len(hits)>1:raise RuntimeError("Duplicate "+name)
    if hits:
        r=hits[0]
    else:
        req=api.files().create(body={"name":name,"parents":[C["drive_folder_id"]]},media_body=MediaFileUpload(str(p),chunksize=64*1024**2,resumable=True),fields="id,name,size,md5Checksum",supportsAllDrives=True)
        r=None
        while r is None:
            status,r=req.next_chunk(num_retries=6)
            if status:print(name,f"{status.progress():.1%}",flush=True)
    if int(r["size"])!=p.stat().st_size or r.get("md5Checksum")!=md5:raise RuntimeError("Drive checksum mismatch: "+name)
    return {"id":r["id"],"name":name,"size":p.stat().st_size,"sha256":sha,"md5":md5}
def ingest(api,cred,root):
    src=root/"sources";src.mkdir(parents=True,exist_ok=True)
    items=children(api)
    for kind in ("base","update","dlc"):
        hits=[x for x in items if x["name"].lower() in (kind+".rar",kind+".nsp")]
        if len(hits)!=1:raise RuntimeError("Place one owned "+kind+".rar or "+kind+".nsp in cup")
        item=hits[0];p=root/item["name"];out=src/(kind+".nsp"); stamp=src/(kind+".json")
        if out.is_file() and stamp.is_file():
            old=json.loads(stamp.read_text())
            if old.get("id")==item["id"] and old.get("md5")==item.get("md5Checksum") and old.get("sha256")==digest(out):
                print("Verified cached NSP:",kind,flush=True);continue
        download_drive_file(api,item,p,credentials=cred)
        if p.suffix.lower()==".rar":
            scratch=root/(kind+"-extract")
            if scratch.exists():shutil.rmtree(scratch)
            scratch.mkdir()
            exe=shutil.which("unrar") or shutil.which("7z")
            if not exe:raise RuntimeError("Install unrar or 7z")
            args=[exe,"t",str(p)]
            subprocess.run(args,check=True)
            args=[exe,"x","-o+",str(p),str(scratch)+"/"] if Path(exe).name=="unrar" else [exe,"x","-y","-o"+str(scratch),str(p)]
            subprocess.run(args,check=True)
            nsps=[x for x in scratch.rglob("*") if x.is_file() and not x.is_symlink() and x.suffix.lower()==".nsp" and x.resolve().is_relative_to(scratch.resolve())]
            if len(nsps)!=1:raise RuntimeError("Expected one NSP in "+kind)
            shutil.copyfile(nsps[0],out)
            shutil.rmtree(scratch)
        else:shutil.copyfile(p,out)
        with out.open("rb") as f:
            if f.read(4)!=b"PFS0":raise RuntimeError("Not an NSP: "+kind)
        sha=digest(out);stamp.write_text(json.dumps({"id":item["id"],"md5":item.get("md5Checksum"),"sha256":sha}));print(kind,sha,flush=True)
    return src
def publish(api,work):
    stage=json.loads((work/"linux-stage.json").read_text())
    for k in ("title_id","package_version","engine_pin","patch_id"):
        if stage[k]!=C[k]:raise RuntimeError("Stage identity mismatch "+k)
    rom=work/"extract/v655360/RomFS.img";aoc=work/"aoc/1.img"
    arc=work.parent/"linux-work.tar"
    excluded={"extract/v655360/RomFS.img","aoc/1.img","shader/cache","shader/ios"}
    with tarfile.open(arc,"w") as t:
        for name in ("extract","profile","patched_v655360","patched_v655360.key","nro_v655360","nro_v655360.key","shader","aoc","aoc.key","logs","linux-stage.json"):
            p=work/name
            if p.exists():t.add(p,arcname=name,filter=lambda x:None if x.issym() or x.islnk() or any(x.name==q or x.name.startswith(q+"/") for q in excluded) else x)
    tag=stage["source_sha256"][:12]
    h={**{k:C[k] for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id")},"linux_stage":stage["stage"],"source_sha256":stage["source_sha256"],"shader_count":stage["shader_count"],"metal_shards":4}
    for key,path,name in (("romfs",rom,"romfs"),("aoc",aoc,"aoc-1"),("work",arc,"linux-work")):
        h[key]=upload(api,path,name+"-"+tag+path.suffix)
    manifest=work.parent/"cup-handoff-ready.json";manifest.write_text(json.dumps(h,indent=2)+"\n")
    upload(api,manifest,"cup-handoff-"+digest(manifest)[:12]+".json")
    print("VERIFIED HANDOFF — commit only this JSON to cup/handoff.json:",flush=True);print(json.dumps(h,indent=2),flush=True)
    return h
