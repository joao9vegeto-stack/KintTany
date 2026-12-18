"""Import personal, authorized archives; persist verified NSPs before Linux work."""
import hashlib,json,os,re,shutil,subprocess,sys,tarfile,time
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from drive_chunks import download_drive_file
from googleapiclient.http import MediaFileUpload
from progress import say,stage,digest_pair,watch
from direct_download import download_direct
C=json.loads((ROOT/"config.json").read_text())
def digest(p,kind="sha256"):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,kind).hexdigest()
def children(api):
    result=[];token=None
    while True:
        r=api.files().list(q="'"+C["drive_folder_id"]+"' in parents and trashed=false",fields="nextPageToken,files(id,name,size,md5Checksum,parents)",pageToken=token,page_size=1000,supportsAllDrives=True,includeItemsFromAllDrives=True).execute(num_retries=5)
        result.extend(r["files"]);token=r.get("nextPageToken")
        if not token:return result
def lookup(api,name):
    matches=[x for x in children(api) if x["name"].casefold()==name.casefold()]
    if len(matches)>1:raise RuntimeError("Arquivos duplicados no Drive: "+name)
    return matches[0] if matches else None
def upload(api,p,name=None,content_addressed=False):
    p=Path(p);sha,md5=digest_pair(p);size=p.stat().st_size
    name=name or p.name
    if content_addressed:
        q=Path(name);name=q.stem+"-"+sha[:16]+q.suffix
    r=lookup(api,name)
    if r:
        say("Verificando arquivo já publicado: "+name)
    else:
        req=api.files().create(body={"name":name,"parents":[C["drive_folder_id"]]},media_body=MediaFileUpload(str(p),chunksize=64*1024**2,resumable=True),fields="id,name,size,md5Checksum",supportsAllDrives=True)
        r=None;t=time.monotonic()
        while r is None:
            status,r=req.next_chunk(num_retries=6)
            if status:
                done=status.resumable_progress
                say(f"UPLOAD {name}: {status.progress():.1%} | {done/2**20:.1f}/{size/2**20:.1f} MiB | {done/2**20/max(.01,time.monotonic()-t):.1f} MiB/s")
    meta=api.files().get(fileId=r["id"],fields="id,name,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
    if meta.get("trashed") or C["drive_folder_id"] not in meta.get("parents",[]) or int(meta.get("size",0))!=size or meta.get("md5Checksum")!=md5:
        raise RuntimeError("Drive checksum mismatch: "+name+"; arquivo local preservado")
    say(f"DRIVE VERIFICADO 100% · {name} · SHA-256 {sha}")
    return {"id":meta["id"],"name":name,"size":size,"sha256":sha,"md5":md5}
def check_nsp(p):
    with p.open("rb") as f:
        if f.read(4)!=b"PFS0":raise RuntimeError("Not an NSP: "+p.name)
def atomic_json(p,doc):
    tmp=p.with_suffix(p.suffix+".part");tmp.write_text(json.dumps(doc,indent=2)+"\n");tmp.replace(p)
def linked_file(api,link,kind):
    """Resolve an authenticated Drive file link, never arbitrary HTTP sources."""
    link=link.strip()
    u=urlsplit(link)
    if u.scheme!="https" or u.hostname!="drive.google.com":
        raise ValueError(kind.upper()+": informe um link HTTPS de arquivo do Google Drive")
    m=re.fullmatch(r"/file/d/([A-Za-z0-9_-]+)(?:/view|/edit|/preview)?/?",u.path)
    query=parse_qs(u.query)
    fid=m.group(1) if m else (query.get("id",[""])[0] if u.path in ("/open","/uc") else "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}",fid):raise ValueError(kind.upper()+": link de arquivo inválido")
    item=api.files().get(fileId=fid,fields="id,name,size,md5Checksum,parents,trashed,capabilities(canDownload)",supportsAllDrives=True).execute(num_retries=5)
    ext=Path(item.get("name","")).suffix.lower()
    if item.get("trashed") or not item.get("capabilities",{}).get("canDownload") or ext not in (".rar",".nsp") or int(item.get("size",0))<=0 or not item.get("md5Checksum"):
        raise ValueError(kind.upper()+": arquivo RAR/NSP indisponível ou sem integridade verificável")
    say(kind.upper()+" · origem do Drive autenticada · "+ext)
    return item,ext

def ingest(api,cred,root,links=None):
    links=links or {}
    src=root/"sources";src.mkdir(parents=True,exist_ok=True)
    records={}
    for index,kind in enumerate(("base","update","dlc"),1):
        with stage(index,3,kind.upper()+" · download / extração / publicação"):
            out=src/(kind+".nsp")
            remote_nsp=lookup(api,kind+".nsp")
            remote_rar=lookup(api,kind+".rar")
            archive=root/(kind+".rar")
            direct_rar=False
            if not remote_nsp and not remote_rar:
                link=links.get(kind,"").strip()
                if link:
                    if urlsplit(link).hostname=="drive.google.com":
                        item,ext=linked_file(api,link,kind)
                        if ext==".nsp":remote_nsp=item
                        else:remote_rar=item
                    else:
                        local,ext,item=download_direct(link,root,kind)
                        if ext==".nsp":
                            check_nsp(local);local.replace(out)
                            records[kind]=upload(api,out,kind+".nsp")
                            continue
                        remote_rar=item;direct_rar=True
            if remote_nsp:
                say("NSP disponível no Drive; não baixar ou extrair RAR novamente")
                record=download_drive_file(api,remote_nsp,out,credentials=cred)
                check_nsp(out)
                records[kind]=upload(api,out,kind+".nsp")
                archive.unlink(missing_ok=True)
                continue
            if not remote_rar:
                raise RuntimeError("Preencha o link HTTPS direto ou do Drive de backup autorizado para "+kind.upper()+" ou disponibilize "+kind+".rar/.nsp na pasta cup")
            say("DOWNLOAD "+kind+".rar")
            if not direct_rar:download_drive_file(api,remote_rar,archive,credentials=cred)
            with archive.open("rb") as f:
                if not f.read(8).startswith(b"Rar!\x1a\x07"):
                    raise RuntimeError("Arquivo não é RAR válido: "+archive.name)
            stamp=src/(kind+".json");old={}
            if stamp.is_file():
                try:old=json.loads(stamp.read_text())
                except (ValueError,OSError):pass
            cached=out.is_file() and old.get("id")==remote_rar["id"] and old.get("md5")==remote_rar.get("md5Checksum") and old.get("sha256")==digest(out)
            if not cached:
                scratch=root/(kind+"-extract")
                if scratch.exists():shutil.rmtree(scratch)
                scratch.mkdir()
                exe=shutil.which("unrar") or shutil.which("7z")
                if not exe:raise RuntimeError("Install unrar or 7z")
                unrar=Path(exe).name=="unrar"
                say("TESTE DE INTEGRIDADE "+archive.name)
                watch([exe,"t","-p-",archive] if unrar else [exe,"t","-y","-bsp1",archive],kind+" CRC",scratch)
                say("EXTRAÇÃO "+archive.name)
                watch([exe,"x","-o+","-p-",archive,str(scratch)+"/"] if unrar else [exe,"x","-y","-bsp1","-o"+str(scratch),archive],kind+" extração",scratch)
                nsps=[x for x in scratch.rglob("*") if x.is_file() and not x.is_symlink() and x.suffix.lower()==".nsp" and x.resolve().is_relative_to(scratch.resolve())]
                if len(nsps)!=1:raise RuntimeError("Esperado um NSP em "+archive.name)
                check_nsp(nsps[0]);nsps[0].replace(out);shutil.rmtree(scratch)
                atomic_json(stamp,{"id":remote_rar["id"],"md5":remote_rar.get("md5Checksum"),"sha256":digest_pair(out)[0]})
            else:say("Extração local verificada; reutilizando")
            check_nsp(out)
            records[kind]=upload(api,out,kind+".nsp")
            # Only remove the local downloaded archive after verified durable publication.
            archive.unlink(missing_ok=True)
            say("RAR LOCAL EXCLUÍDO · NSP confirmado no Drive · original remoto preservado")
    atomic_json(root/"cup-sources.json",records)
    upload(api,root/"cup-sources.json",content_addressed=True)
    return src
def pack_workspace(work,arc):
    excluded={"extract/v655360/RomFS.img","aoc/1.img","shader/cache","shader/ios"}
    names=("extract","profile","patched_v655360","patched_v655360.key","nro_v655360","nro_v655360.key","shader","aoc","aoc.key","logs","linux-stage.json")
    def keep(x):return not x.issym() and not x.islnk() and not any(x.name==q or x.name.startswith(q+"/") for q in excluded)
    candidates=[]
    for name in names:
        p=work/name
        if p.exists():
            for f in ([p] if p.is_file() else p.rglob("*")):
                n=f.relative_to(work).as_posix()
                if f.is_file() and not f.is_symlink() and not any(n==q or n.startswith(q+"/") for q in excluded):candidates.append((f,n))
    candidates.sort(key=lambda x:x[1]);total=sum(p.stat().st_size for p,_ in candidates)
    tmp=arc.with_suffix(".tar.part");done=0;t=time.monotonic();last=0
    with tarfile.open(tmp,"w") as tar:
        for p,n in candidates:
            tar.add(p,arcname=n,recursive=False);done+=p.stat().st_size
            now=time.monotonic()
            if now-last>=5 or done==total:
                say(f"EMPACOTANDO LINUX: {done/max(1,total):.1%} | {done/2**20:.1f}/{total/2**20:.1f} MiB | {now-t:.0f}s");last=now
    tmp.replace(arc)
def source_identity(source):
    hashes={p.name:digest(p) for p in sorted(source.glob("*.nsp"))}
    if len(hashes)!=3:raise RuntimeError("NSP family incomplete")
    return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()
def restore_ready(api,source):
    expected=source_identity(source)
    for item in children(api):
        name=item["name"]
        if not name.startswith("cup-handoff-") or not name.endswith(".json") or int(item.get("size",0))>65536:continue
        try:
            h=json.loads(api.files().get_media(fileId=item["id"],supportsAllDrives=True).execute(num_retries=5))
            if h.get("source_sha256")!=expected or h.get("linux_stage")!="build_shaders" or int(h.get("shader_count",0))<3000 or h.get("metal_shards")!=4:continue
            if any(h.get(k)!=C[k] for k in ("project","branch","title_id","package_version","engine_pin","patch_id","drive_folder_id")):continue
            for k in ("romfs","aoc","work"):
                record=h[k]
                meta=api.files().get(fileId=record["id"],fields="id,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
                if meta.get("trashed") or C["drive_folder_id"] not in meta.get("parents",[]) or int(meta["size"])!=int(record["size"]) or meta.get("md5Checksum")!=record["md5"]:raise RuntimeError("stale asset")
            say("HANDOFF já verificado no Drive; não repetir rewrite/shader split")
            print(json.dumps(h,indent=2),flush=True)
            return h
        except (ValueError,KeyError,TypeError,RuntimeError):continue
    return None
def publish(api,work):
    stage_doc=json.loads((work/"linux-stage.json").read_text())
    for k in ("title_id","package_version","engine_pin","patch_id"):
        if stage_doc[k]!=C[k]:raise RuntimeError("Stage identity mismatch "+k)
    rom=work/"extract/v655360/RomFS.img";aoc=work/"aoc/1.img";arc=work.parent/"linux-work.tar"
    tag=stage_doc["source_sha256"][:12]
    h={**{k:C[k] for k in ("project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id")},"linux_stage":stage_doc["stage"],"source_sha256":stage_doc["source_sha256"],"shader_count":stage_doc["shader_count"],"metal_shards":4}
    with stage(1,4,"Publicar RomFS"):
        h["romfs"]=upload(api,rom,"romfs-"+tag+".img")
    with stage(2,4,"Publicar DLC AOC"):
        h["aoc"]=upload(api,aoc,"aoc-1-"+tag+".img")
    with stage(3,4,"Empacotar e publicar workspace Linux"):
        pack_workspace(work,arc)
        h["work"]=upload(api,arc,"linux-work.tar",content_addressed=True)
    with stage(4,4,"Publicar manifesto de handoff"):
        manifest=work.parent/"cup-handoff-ready.json";atomic_json(manifest,h)
        upload(api,manifest,"cup-handoff.json",content_addressed=True)
        say("HANDOFF VALIDADO — pronto para commit de cup/handoff.json; não disparado pelo Colab")
        print(json.dumps(h,indent=2),flush=True)
    return h
