"""Parallel bounded compilation, verified private checkpoint of generated objects.
No original executable, CPK, source or secrets are uploaded. Never store objects
in the public repository or public Actions artifacts."""
import concurrent.futures as cf
import hashlib,json,os,re,signal,subprocess,time,zipfile
from pathlib import Path

DEST="15ElpjUfXZRyKmDc9XKnb0iWcFaEh-BRN"
PARENT="15A_cjEye6luQzy8E7j97BzkbcWrNgv0m"
PENDING="SSSS2iOS-AOT-private-checkpoint.pending"
NAME="SSSS2iOS-AOT-private-checkpoint.zip"
PREFIX='#include "cpu.h"\n#include <stdio.h>\n#include <stdlib.h>\nvoid dispatch(CPU*,uint32_t);\nvoid dispatch_jmp(CPU*,uint32_t);\n'
MAX_CACHE=1024*1024*1024
# Imported by native_recovery before any guest/probe subprocess. Keep the
# private upload credential in this coordinator, not in child environments.
_SECRET=os.environ.pop("GOOGLE_SERVICE_ACCOUNT_JSON",None)
_CACHES={}

def digest(data):return hashlib.sha256(data).hexdigest()
def file_sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def partition(pending,mandatory,max_items=32,max_bytes=256*1024):
    # Deterministic batches; mandatory addresses first, then sorted
    # addresses. Bound generated source size as well as function count.
    ordered=sorted(pending,key=lambda x:(x[0] not in mandatory,x[0]))
    result=[];group=[];size=0
    for item in ordered:
        n=len(item[1].encode())
        if group and (len(group)>=max_items or size+n>max_bytes):
            result.append(group);group=[];size=0
        group.append(item);size+=n
    if group:result.append(group)
    return result

CPU_HELPER=re.compile(r"\bssss_(?:rdtsc|cpuid|pushad|popad)\s*\(")
def source(batch,header_sha=""):
    body="\n".join(s for _,s in batch)
    # Preserve exact Build31 source and keys for objects that did not
    # use the missing CPU helper header. Include the real header identity
    # only when needed, so its changes cannot silently reuse stale code.
    extra=('#include "ssss_cpu_query.h"\n/* cpu-query sha256: '+header_sha+' */\n') if CPU_HELPER.search(body) else ""
    return (PREFIX+extra+body).encode()
def object_key(identity,batch,header_sha=""):return digest(identity.encode()+b"\0"+source(batch,header_sha))

def reuse_plan(group,has):
    """Recover original successful sub-batches from the binary split tree.
    Do not merge them with rejected siblings and invalidate their keys."""
    if has(group):return [group],True
    if len(group)<=1:return [group],False
    mid=len(group)//2
    left,lh=reuse_plan(group[:mid],has);right,rh=reuse_plan(group[mid:],has)
    return (left+right,True) if lh or rh else ([group],False)

class Checkpoint:
    def __init__(self,folder,identity,remote=True):
        self.folder=folder;folder.mkdir(parents=True,exist_ok=True)
        self.identity=identity;self.entries={};self.api=None;self.dirty=0;self.saved=time.monotonic()
        self.retry_after=0
        secret=_SECRET if remote else None
        if not secret:
            print("SSSS_AOT_CHECKPOINT_DISABLED missing private credential",flush=True);return
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        cred=service_account.Credentials.from_service_account_info(json.loads(secret),scopes=["https://www.googleapis.com/auth/drive"])
        self.api=build("drive","v3",credentials=cred,cache_discovery=False)
        meta=self.meta()
        if meta["name"]==PENDING:return
        if meta["name"]!=NAME:raise RuntimeError("Unexpected private checkpoint name")
        if int(meta.get("size",0))>MAX_CACHE:raise RuntimeError("Private checkpoint too large")
        from googleapiclient.http import MediaIoBaseDownload
        path=folder/"restore.zip"
        with path.open("wb") as f:
            req=self.api.files().get_media(fileId=DEST,supportsAllDrives=True)
            dl=MediaIoBaseDownload(f,req,chunksize=16*1024*1024)
            done=False
            while not done:
                status,done=dl.next_chunk(num_retries=3)
                if status:print(f"AOT checkpoint restore {status.progress()*100:.1f}%",flush=True)
        if file_sha(path)!=meta.get("sha256Checksum"):raise RuntimeError("Checkpoint download checksum mismatch")
        with zipfile.ZipFile(path) as z:
            manifest=json.loads(z.read("manifest.json"))
            if manifest.get("identity")==identity:
                total=0
                for key,item in manifest["objects"].items():
                    if not re.fullmatch(r"[0-9a-f]{64}",key):raise RuntimeError("Bad checkpoint key")
                    info=z.getinfo(key+".o");total+=info.file_size
                    if total>MAX_CACHE or info.file_size!=item["size"]:raise RuntimeError("Bad checkpoint object size")
                    data=z.read(info)
                    if digest(data)!=item["sha256"]:raise RuntimeError("Bad checkpoint object checksum")
                    (folder/(key+".o")).write_bytes(data);self.entries[key]=item
            else:
                print("SSSS_AOT_CHECKPOINT_INCOMPATIBLE compiler/ABI changed; no reuse",flush=True)
        path.unlink()
        print("SSSS_AOT_CHECKPOINT_RESTORED",len(self.entries),"objects",flush=True)
    def meta(self):
        m=self.api.files().get(fileId=DEST,supportsAllDrives=True,fields="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)").execute()
        if m.get("trashed") or PARENT not in m.get("parents",[]) or not m.get("permissions") or any(p.get("type")!="user" for p in m["permissions"]):
            raise RuntimeError("Checkpoint must remain private in expected folder")
        return m
    def add(self,key,path,addresses):
        self.entries[key]={"sha256":file_sha(path),"size":path.stat().st_size,"addresses":sorted(addresses)}
        self.dirty+=len(addresses)
    def save(self,force=False):
        if not self.api or not self.dirty:return
        if not force and time.monotonic()<self.retry_after:return
        if not force and self.dirty<512 and time.monotonic()-self.saved<240:return
        try:self._save()
        except Exception as exc:
            # Never upload to a destination that fails the privacy check.
            # A network failure must not discard an otherwise valid build.
            self.retry_after=time.monotonic()+120
            print("SSSS_AOT_CHECKPOINT_SAVE_FAILED",type(exc).__name__,"local objects retained",flush=True)
    def _save(self):
        from googleapiclient.http import MediaFileUpload
        before=self.meta()
        if before["name"] not in (PENDING,NAME):raise RuntimeError("Refuse unexpected checkpoint overwrite")
        path=self.folder/"checkpoint.zip"
        with zipfile.ZipFile(path,"w",zipfile.ZIP_DEFLATED,compresslevel=1) as z:
            z.writestr("manifest.json",json.dumps({"identity":self.identity,"objects":self.entries},sort_keys=True))
            for key in sorted(self.entries):z.write(self.folder/(key+".o"),key+".o")
        if path.stat().st_size>MAX_CACHE:raise RuntimeError("Checkpoint exceeds size budget")
        sha=file_sha(path)
        req=self.api.files().update(fileId=DEST,body={"name":NAME},media_body=MediaFileUpload(str(path),mimetype="application/zip",resumable=True,chunksize=16*1024*1024),fields="id,name,size,sha256Checksum",supportsAllDrives=True)
        result=None
        while result is None:
            progress,result=req.next_chunk(num_retries=3)
            if progress:print(f"AOT checkpoint upload {progress.progress()*100:.1f}%",flush=True)
        after=self.meta()
        if after["name"]!=NAME or after.get("sha256Checksum")!=sha or int(after["size"])!=path.stat().st_size:raise RuntimeError("Checkpoint write verification failed")
        path.unlink();self.dirty=0;self.saved=time.monotonic()
        print("SSSS_AOT_CHECKPOINT_SAVED",len(self.entries),"objects",sha,flush=True)

def compile_pending(recovery,pending,mandatory,start):
    import integrate as I
    if not pending:return [],set()
    version=subprocess.check_output(["xcrun","--sdk","iphoneos","clang","--version"])
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-version"])
    identity=digest(b"ssss-aot-batch-v1\0"+version+sdk+(I.R/"cpu.h").read_bytes()+str(I.prior.EXE[2]).encode()+b"arm64-apple-ios26.0|gnu11|O1|implicit-function-error")
    # Reuse the same checkpoint object in repeated recovery rounds of this process.
    cache=_CACHES.get(identity)
    if cache is None:
        try:cache=Checkpoint(I.R/"private-aot-objects",identity)
        except Exception as exc:
            # A damaged/unavailable checkpoint is never trusted.
            print("SSSS_AOT_CHECKPOINT_RESTORE_FAILED",type(exc).__name__,flush=True)
            cache=Checkpoint(I.R/"private-aot-objects",identity,remote=False)
        _CACHES[identity]=cache
    header_sha=file_sha(I.R/"ssss_cpu_query.h")
    # The header is supplied by the existing CPU-query stage. Validate it
    # before launching thousands of compilers.
    for helper in ("ssss_rdtsc","ssss_cpuid","ssss_pushad","ssss_popad"):
        if helper not in (I.R/"ssss_cpu_query.h").read_text():raise RuntimeError("Missing CPU helper "+helper)
    probe=cache.folder/"cpu-helper-preflight.c"
    probe.write_bytes(source([(0,"void ssss_check_cpu_helpers(CPU*c){ssss_rdtsc(c);ssss_cpuid(c);ssss_pushad(c);ssss_popad(c);}")],header_sha))
    try:subprocess.run(recovery.flags+["-fsyntax-only",str(probe)],check=True,timeout=30)
    finally:probe.unlink(missing_ok=True)
    print("SSSS_AOT_CPU_HELPER_PREFLIGHT_OK",flush=True)
    original=partition(pending,mandatory)
    groups=[]
    def available(group):
        key=object_key(identity,group,header_sha)
        return key in cache.entries and (cache.folder/(key+".o")).is_file()
    for group in original:groups.extend(reuse_plan(group,available)[0])
    planned=sum(len(g) for g in groups if available(g))
    print(f"SSSS_AOT_REUSE_PLAN cached_entries={planned} pending_entries={len(pending)-planned}",flush=True)
    workers=max(1,min(3,os.cpu_count() or 1,int(os.environ.get("SSSS_AOT_WORKERS","2"))))
    print(f"SSSS_AOT_PARALLEL_COMPILE_START entries={len(pending)} batches={len(groups)} workers={workers}",flush=True)
    # Each worker uses distinct content-addressed paths; all manifest changes
    # and uploads happen in the coordinator only. No concurrent library edits.
    def compile_group(group):
        key=object_key(identity,group,header_sha);obj=cache.folder/(key+".o")
        addresses={a for a,_ in group}
        entry=cache.entries.get(key)
        if entry and obj.is_file() and sorted(addresses)==entry["addresses"] and file_sha(obj)==entry["sha256"]:
            if set(I.native_addresses(obj))==addresses:return [(key,obj,addresses,True)],[]
        src=cache.folder/(key+".c");tmp=cache.folder/(key+".tmp.o")
        src.write_bytes(source(group,header_sha))
        reason=""
        try:
            # Kill the entire clang driver/frontend process group on timeout.
            with subprocess.Popen(recovery.flags+["-c",str(src),"-o",str(tmp)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True) as proc:
                try:
                    _,stderr=proc.communicate(timeout=180)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.communicate()
                    raise
                if proc.returncode==0 and set(I.native_addresses(tmp))==addresses:
                    os.replace(tmp,obj);return [(key,obj,addresses,False)],[]
                errors=[line for line in stderr.splitlines() if "error:" in line]
                reason=("\n".join(errors) or stderr or "native symbol mismatch")[:1500]
        except subprocess.TimeoutExpired:reason="compiler timeout (180s)"
        finally:
            src.unlink(missing_ok=True);tmp.unlink(missing_ok=True)
        if len(group)>1:
            mid=len(group)//2
            print(f"SSSS_AOT_BATCH_SPLIT entries={len(group)} reason={reason[:160]}",flush=True)
            a,b=compile_group(group[:mid]);c,d=compile_group(group[mid:]);return a+c,b+d
        return [],[(group[0][0],reason)]
    objects=[];accepted=set();done=0;hits=0
    with cf.ThreadPoolExecutor(max_workers=workers) as pool:
        futures={pool.submit(compile_group,g):len(g) for g in groups}
        remaining=set(futures)
        while remaining:
            ready,remaining=cf.wait(remaining,timeout=15,return_when=cf.FIRST_COMPLETED)
            if not ready:
                print(f"AOT compile heartbeat {done}/{len(pending)} | {len(accepted)} accepted | {len(remaining)} batches outstanding",flush=True)
                continue
            for f in ready:
                result,rejected=f.result()
                for key,obj,addresses,hit in result:
                    objects.append(obj);accepted.update(addresses)
                    if hit:hits+=len(addresses)
                    else:cache.add(key,obj,addresses)
                for a,reason in rejected:recovery.rejected[f"{a:08x}"]=reason
                done+=futures[f]
                elapsed=time.monotonic()-start
                print(f"AOT compile {done}/{len(pending)} ({100*done/len(pending):.1f}%) | {len(accepted)} accepted | {hits} reused | {elapsed:.1f}s elapsed",flush=True)
            cache.save()
        cache.save(force=True)
    return sorted(objects),accepted
