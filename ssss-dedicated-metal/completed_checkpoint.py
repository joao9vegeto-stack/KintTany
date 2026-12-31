"""Restore the completed Build33 AOT inventory without repeating discovery.
Immutable private backup, compiler/ABI guard and per-member Mach-O validation.
Fall back to the original discovery path if the backup cannot be trusted."""
import hashlib,json,os,re,struct,subprocess,zipfile
from pathlib import Path
BACKUP="1SEG9yzzbhpecHh9_2uQKfg3hiGWTj24F"
NAME="SSSS2iOS-AOT-checkpoint-build33-backup.zip"
SHA="c83566d77c28fa02dba5536b1cc68bc472cca2b0767ee2500da67b031a88d7b6"
IDENTITY="98149f4fe38ab2a10477c282254035dc2195bb5f56735c88338bd1b60ef72762"
SIZE=173529882
BASE=150512
ADDED=42245
OBJECTS=6163
ORIGIN="ae5391ddde64061d497de5e3c0f42716fc72fab1"
# Only the reviewed Build34 changes may use this direct restore. Later
# changes to the lifter/ABI must return to source-keyed recovery.
ALLOWED={
 "ssss-dedicated-metal/prepare.py","ssss-dedicated-metal/resumable_aot.py",
 "ssss-dedicated-metal/device_fidelity.py","ssss-dedicated-metal/upload-visual-audit.py",
 "ssss-dedicated-metal/completed_checkpoint.py","ssss-dedicated-metal/scene_followup.py",
 "ssss-dedicated-metal/build33-findings.md"
}
def symbols(data):
    magic,cpu,_,typ,ncmd,sz,_,_=struct.unpack_from("<IiiIIIII",data)
    if (magic,cpu,typ)!=(0xfeedfacf,0x100000c,1) or 32+sz>len(data):
        raise ValueError("Not an ARM64 Mach-O object")
    off=32;out=[];found=0
    for _ in range(ncmd):
        cmd,n=struct.unpack_from("<II",data,off)
        if n<8 or off+n>32+sz:raise ValueError("Invalid Mach-O load command")
        if cmd==2:
            found+=1
            if n<24:raise ValueError("Invalid symbol command")
            _,_,symoff,ns,stroff,ss=struct.unpack_from("<6I",data,off)
            if symoff+16*ns>len(data) or stroff+ss>len(data):raise ValueError("Invalid symbol table")
            for j in range(ns):
                si,t,sec,desc,val=struct.unpack_from("<IBBHQ",data,symoff+j*16)
                if t&0xe0 or (t&0xf)!=0xf:continue
                if si>=ss:raise ValueError("Invalid symbol name")
                name=data[stroff+si:data.index(b"\0",stroff+si,stroff+ss)]
                match=re.fullmatch(rb"_L_([0-9A-Fa-f]{8})",name)
                if match:out.append(int(match[1],16))
        off+=n
    if found!=1 or off!=32+sz or len(set(out))!=len(out):raise ValueError("Invalid or duplicate native symbols")
    return sorted(out)
def _prepare(recovery,I,B):
    if len(recovery.known)!=BASE:raise RuntimeError("Unexpected base inventory")
    # git may have a shallow checkout; verify tree object against the pinned
    # source files directly, without fetching or trusting a remote branch.
    root=Path(__file__).resolve().parents[1]
    pinned={
      "ssss-host/native_recovery.py":"bbfb1c1bab6678caf7aff51f22834a251b865a89",
      "ssss-aot-closure/prepare.py":"d5cf5db132dd7889abbc47d686c54a316a64081e",
      "ssss-dedicated-metal/global_switch_scan.py":"8a8dd661b973245a7de4a5366533d8f42140d510",
      "ssss-dedicated-metal/global_contract.py":"4d130d5ef2bec078e652b913b63e25c5da43a8b8",
      "ssss-dedicated-metal/collision_batch.py":"ec4bacbb2c17eee97a9af533ada2cc0d40054966",
      "ssss-dedicated-metal/visual_audit.py":"9287e6bdbb65a71e3b360739c309f79726c78db0",
      "ssss-dedicated-metal/aot_batch.py":"e00de84e34c7fae47d2d599a584b45c58642ea3d",
      "ssss-cpu-query/prepare.py":"1a1bebb2aa9e5e67b8eca028feef6654bfaf8b58",
      "ssss-aot-closure/discover.py":"cd200131919c071d8ca5e10fd2262a2ed30ed378",
      "ssss-dedicated-metal/apk_symbol_audit.py":"b5feeebd317f618680287132909b5755a9b1a4e7",
      "ssss-dedicated-metal/shader_depth_contract.py":"74ddc0ad1673fa8af77d9d9fe07664b215328d00"
    }
    for path,sha in pinned.items():
        if subprocess.check_output(["git","rev-parse","HEAD:"+path],cwd=root,text=True).strip()!=sha:
            raise RuntimeError("AOT source changed")
    version=subprocess.check_output(["xcrun","--sdk","iphoneos","clang","--version"])
    sdk=subprocess.check_output(["xcrun","--sdk","iphoneos","--show-sdk-version"])
    identity=B.digest(b"ssss-aot-batch-v1\0"+version+sdk+(I.R/"cpu.h").read_bytes()+str(I.prior.EXE[2]).encode()+b"arm64-apple-ios26.0|gnu11|O1|implicit-function-error")
    if identity!=IDENTITY or not B._SECRET:raise RuntimeError("Compiler/ABI or private credential mismatch")
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaIoBaseDownload
    cred=service_account.Credentials.from_service_account_info(json.loads(B._SECRET),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    meta=api.files().get(fileId=BACKUP,fields="id,name,size,sha256Checksum,parents,trashed,permissions(type,role)",supportsAllDrives=True).execute()
    if meta.get("trashed") or B.PARENT not in meta.get("parents",[]) or not meta.get("permissions") or any(p.get("type")!="user" for p in meta["permissions"]) or meta.get("name")!=NAME or meta.get("sha256Checksum")!=SHA or int(meta.get("size",0))!=SIZE:
        raise RuntimeError("Immutable backup metadata mismatch")
    folder=I.R/"completed-build33";folder.mkdir(parents=True,exist_ok=True)
    archive=folder/"backup.zip"
    with archive.open("wb") as f:
        dl=MediaIoBaseDownload(f,api.files().get_media(fileId=BACKUP,supportsAllDrives=True),chunksize=16*1024*1024)
        done=False
        while not done:
            status,done=dl.next_chunk(num_retries=3)
            if status:print(f"Build33 native backup download {status.progress()*100:.1f}%",flush=True)
    if archive.stat().st_size!=SIZE or B.file_sha(archive)!=SHA:raise RuntimeError("Backup checksum mismatch")
    added=set();objects=[]
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read("manifest.json"))
        entries=manifest["objects"]
        if manifest["identity"]!=identity or len(entries)!=OBJECTS or len(z.namelist())!=OBJECTS+1:
            raise RuntimeError("Backup manifest mismatch")
        size=0
        for i,(key,item) in enumerate(sorted(entries.items()),1):
            if not re.fullmatch(r"[0-9a-f]{64}",key):raise ValueError("Invalid object key")
            info=z.getinfo(key+".o");size+=info.file_size
            if size>B.MAX_CACHE or info.file_size!=item["size"]:raise ValueError("Object size mismatch")
            data=z.read(info)
            if B.digest(data)!=item["sha256"]:raise ValueError("Object checksum mismatch")
            addr=symbols(data)
            if addr!=item["addresses"] or added.intersection(addr) or recovery.known.intersection(addr):raise ValueError("Object symbol inventory mismatch")
            added.update(addr)
            path=folder/(key+".o");path.write_bytes(data);objects.append(path)
            if i%512==0 or i==OBJECTS:print(f"Build33 native object verification {i}/{OBJECTS} ({i*100/OBJECTS:.1f}%) | {len(added)} entries",flush=True)
    if len(added)!=ADDED:raise RuntimeError("Completed address count mismatch")
    newlib=I.R/"libssss_aot_completed33.a"
    filelist=folder/"objects.list";filelist.write_text("\n".join(str(x) for x in [recovery.lib,*objects])+"\n")
    I.run(["xcrun","libtool","-static","-o",str(newlib),"-filelist",str(filelist)])
    actual=set(I.native_addresses(newlib))
    if actual!=recovery.known|added or len(actual)!=BASE+ADDED:raise RuntimeError("Merged native archive inventory mismatch")
    return newlib,actual
def restore(recovery):
    import integrate as I
    import aot_batch as B
    if len(recovery.known)!=BASE:return False
    try:newlib,actual=_prepare(recovery,I,B)
    except Exception as exc:
        print("SSSS_COMPLETED_CHECKPOINT_FALLBACK",type(exc).__name__,str(exc)[:160],flush=True)
        return False
    # Commit only after all checks; failures below are hard failures, never
    # silently fall back with a partly committed library.
    os.replace(newlib,recovery.lib);recovery.known=actual
    I.write_registry(actual)
    recovery.rounds.append({"restored_build":33,"compiled":0,"reused":ADDED,"objects":OBJECTS,"sha256":SHA})
    recovery.report()
    summary={"restored_build":33,"checkpoint_sha256":SHA,"native_entries":len(actual),
             "reused":ADDED,"objects":OBJECTS,"previous_global_census_completed":True}
    I.report("aot-discovery.json",summary)
    I.report("apk-symbol-audit.json",summary)
    (I.R/"apk-symbol-audit-completed.json").write_text(json.dumps(summary))
    print("SSSS_COMPLETED_CHECKPOINT_RESTORED",json.dumps(summary),flush=True)
    return True
