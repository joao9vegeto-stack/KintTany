"""Import personal, authorized archives; persist verified XCIs before Linux work."""
import hashlib,json,os,re,shutil,subprocess,sys,tarfile,time
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from drive_chunks import download_drive_file
from googleapiclient.http import MediaFileUpload
from progress import say,stage,digest_pair,watch
from target_config import C,TARGET
def digest(p,kind="sha256"):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,kind).hexdigest()
def children(api):
    result=[];token=None
    while True:
        r=api.files().list(q="'"+C["drive_folder_id"]+"' in parents and trashed=false",fields="nextPageToken,files(id,name,size,md5Checksum,parents)",pageToken=token,pageSize=1000,supportsAllDrives=True,includeItemsFromAllDrives=True).execute(num_retries=5)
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

def atomic_json(p,doc):
    tmp=p.with_suffix(p.suffix+".part");tmp.write_text(json.dumps(doc,indent=2)+"\n");tmp.replace(p)
def check_xci(p):
    with Path(p).open("rb") as f:
        f.seek(0x100)
        if f.read(4)!=b"HEAD":raise RuntimeError("Not a valid XCI header")
def clean_parts(root):
    for p in (root/"parts").glob("rebel.xci.zip.*"):p.unlink()
    scratch=root/"unzip"
    if scratch.exists():shutil.rmtree(scratch)
def ingest(api,cred,root,urls):
    from download_parts import download_part
    src=root/"sources";src.mkdir(parents=True,exist_ok=True)
    out=src/"rebel-collection.xci"
    remote=lookup(api,out.name)
    if remote:
        download_drive_file(api,remote,out,credentials=cred)
        check_xci(out)
        clean_parts(root)
        say("XCI verificado do Drive; sem repetir download das partes")
        return src
    if out.is_file():
        check_xci(out)
        upload(api,out,out.name)
        clean_parts(root)
        return src
    if len(urls)!=3:raise RuntimeError("Three authorized ZIP volume URLs required for first ingest")
    parts=root/"parts";parts.mkdir(exist_ok=True)
    first=parts/"rebel.xci.zip.001"
    for i,url in enumerate(urls,1):
        with stage(i,3,"Download volume ZIP "+str(i)):
            download_part(url,parts/f"rebel.xci.zip.{i:03d}",i)
    exe=shutil.which("7z") or shutil.which("7zz")
    if not exe:raise RuntimeError("7-Zip missing")
    scratch=root/"unzip"
    if scratch.exists():shutil.rmtree(scratch)
    scratch.mkdir()
    watch([exe,"t","-y","-bsp1",first],"ZIP CRC",scratch)
    watch([exe,"x","-y","-bsp1","-o"+str(scratch),first],"ZIP extract",scratch)
    files=[p for p in scratch.rglob("*") if p.is_file() and not p.is_symlink() and p.suffix.lower()==".xci" and p.resolve().is_relative_to(scratch.resolve())]
    if not files:
        zips=[p for p in scratch.rglob("*.zip") if p.is_file() and not p.is_symlink()]
        if len(zips)==1:
            nested=scratch/"nested";nested.mkdir()
            watch([exe,"t","-y","-bsp1",zips[0]],"Nested ZIP CRC",nested)
            watch([exe,"x","-y","-bsp1","-o"+str(nested),zips[0]],"Nested ZIP extract",nested)
            files=[p for p in nested.rglob("*.xci") if p.is_file() and not p.is_symlink()]
    if len(files)!=1:raise RuntimeError("Expected exactly one XCI")
    check_xci(files[0]);files[0].replace(out)
    record=upload(api,out,out.name)
    atomic_json(root/"source-xci.json",record)
    upload(api,root/"source-xci.json",content_addressed=True)
    clean_parts(root)
    say("XCI publicado e verificado; três ZIP locais removidos")
    return src
def source_identity(source):
    p=source/"rebel-collection.xci";check_xci(p)
    return digest(p)
def pack_workspace(work,arc):
    names=("extract","profile","patched_v0","patched_v0.key","nro_v0","nro_v0.key","shader","aoc.key","logs","linux-stage.json")
    def skip(n):
        return n=="extract/v0/RomFS.img" or n.startswith("shader/cache/") or n.startswith("shader/ios/")
    with tarfile.open(arc.with_suffix(".tar.part"),"w") as tar:
        for name in names:
            p=work/name
            for f in ([p] if p.is_file() else p.rglob("*")):
                n=f.relative_to(work).as_posix()
                if f.is_file() and not f.is_symlink() and not skip(n):tar.add(f,arcname=n,recursive=False)
    arc.with_suffix(".tar.part").replace(arc)
def restore_ready(api,source):
    expected=source_identity(source)
    for item in children(api):
        name=item["name"]
        if not name.startswith(TARGET+"-handoff-") or not name.endswith(".json") or int(item.get("size",0))>262144:continue
        try:
            h=json.loads(api.files().get_media(fileId=item["id"],supportsAllDrives=True).execute(num_retries=5))
            if h.get("source_sha256")!=expected or h.get("linux_stage")!="build_shaders" or int(h.get("shader_count",0))<C["min_shader_count"] or h.get("metal_shards")!=C["shards"]:continue
            if any(h.get(k)!=C[k] for k in ("target","project","branch","title_id","package_version","engine_pin","patch_id","drive_folder_id")):continue
            for record in [h["romfs"],h["work"],*h["aoc"].values()]:
                meta=api.files().get(fileId=record["id"],fields="id,size,md5Checksum,parents,trashed",supportsAllDrives=True).execute(num_retries=5)
                if meta.get("trashed") or C["drive_folder_id"] not in meta.get("parents",[]) or int(meta["size"])!=int(record["size"]) or meta.get("md5Checksum")!=record["md5"]:raise RuntimeError("stale asset")
            if TARGET=="rogue" and "1" not in h["aoc"]:continue
            say("HANDOFF verificado reutilizado");print(json.dumps(h,indent=2),flush=True);return h
        except (ValueError,KeyError,TypeError,RuntimeError):continue
    return None
def publish(api,work):
    s=json.loads((work/"linux-stage.json").read_text())
    for k in ("target","title_id","package_version","engine_pin","patch_id"):
        if s[k]!=C[k]:raise RuntimeError("Stage identity mismatch "+k)
    h={**{k:C[k] for k in ("target","project","branch","title_id","package_version","engine_pin","drive_folder_id","patch_id")}, "linux_stage":s["stage"],"source_sha256":s["source_sha256"],"shader_count":s["shader_count"],"metal_shards":C["shards"],"aoc":{}}
    tag=s["source_sha256"][:12]
    h["romfs"]=upload(api,work/"extract/v0/RomFS.img",TARGET+"-romfs-"+tag+".img")
    for p in sorted((work/"aoc").glob("*.img")):
        h["aoc"][p.stem]=upload(api,p,"rebel-aoc-"+p.stem+"-"+tag+".img")
    if TARGET=="rogue" and "1" not in h["aoc"]:raise RuntimeError("Missing Rogue AOC 1")
    arc=work.parent/(TARGET+"-linux-work.tar");pack_workspace(work,arc)
    h["work"]=upload(api,arc,TARGET+"-linux-work.tar",content_addressed=True)
    manifest=work.parent/(TARGET+"-handoff-ready.json");atomic_json(manifest,h)
    upload(api,manifest,TARGET+"-handoff.json",content_addressed=True)
    print(json.dumps(h,indent=2),flush=True)
    say("HANDOFF VALIDADO — pronto para commit de rogue/handoff-"+TARGET+".json")
    return h
