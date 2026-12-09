"""Inspect the exact NSO behind the first iOS abort; no shader compilation."""
import json, os, re, struct, subprocess, sys, tarfile
from pathlib import Path
from google.oauth2 import service_account
from googleapiclient.discovery import build
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from drive_chunks import download_drive_file

ROOT=Path(__file__).resolve().parent
h=json.loads((ROOT/"handoff.json").read_text())
c=json.loads((ROOT/"config.json").read_text())
assert h["title_id"]==c["title_id"]=="0400341027E14000"
assert h["engine_pin"]==c["engine_pin"]
tmp=Path(os.environ["RUNNER_TEMP"])/"sblade-memory-audit"
tmp.mkdir(exist_ok=True)
cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
api=build("drive","v3",credentials=cred,cache_discovery=False)
item=h["work"]
meta=api.files().get(fileId=item["id"],fields="id,name,size,md5Checksum,parents",supportsAllDrives=True).execute()
assert c["drive_folder_id"] in meta["parents"]
assert int(meta["size"])==int(item["size"]) and meta["md5Checksum"]==item["md5"]
archive=tmp/"linux-work.tar"
download_drive_file(api,{**meta,**item},archive,credentials=cred)
wanted=("extract/v0/ExeFS/main","extract/v0/ExeFS/sdk","patched_v0/main.patched.bin","patched_v0/main.fixups.tsv","patched_v0/main.changed.tsv","patched_v0/main.obs.tsv","patched_v0/sdk.obs.tsv")
with tarfile.open(archive) as z:
    for name in wanted:
        matches=[m for m in z.getmembers() if m.name.lstrip("./")==name and m.isfile()]
        assert len(matches)==1,name
        dest=tmp/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        with z.extractfile(matches[0]) as inp,dest.open("wb") as out:
            import shutil
            shutil.copyfileobj(inp,out,8*1024**2)
archive.unlink()
engine=tmp/"engine"
subprocess.run(["git","init","-q",str(engine)],check=True)
subprocess.run(["git","-C",str(engine),"fetch","--depth","1",c["engine_repo"],c["engine_pin"]],check=True)
subprocess.run(["git","-C",str(engine),"checkout","--detach","FETCH_HEAD"],check=True)
sys.path.insert(0,str(engine/"dm/tools"))
import nso, ue_region, ue_malloc, nso_syms
m=nso.read(tmp/"extract/v0/ExeFS/main")
img=bytes(m.image)
patched=tmp/"patched_v0/main.patched.bin"
md=Cs(CS_ARCH_ARM64,CS_MODE_ARM);md.detail=True
print("BUILD_ID",m.build_id.hex(),"TEXT_END",hex(m.text_end),flush=True)
def dis(label, buf, start, end):
    print("\n"+label,flush=True)
    for i in md.disasm(buf[start:end],start):
        print(f"{i.address:#010x} {i.bytes.hex()} {i.mnemonic:8} {i.op_str}",flush=True)
dis("ORIGINAL startup reservation and abort caller",img,0x87cb200,0x87cb350)
with patched.open("rb") as f:
    f.seek(0x87cb200); data=f.read(0x150)
print("\nREWRITTEN startup reservation and abort caller",flush=True)
for i in md.disasm(data,0x87cb200): print(f"{i.address:#010x} {i.bytes.hex()} {i.mnemonic:8} {i.op_str}",flush=True)
stubs=ue_region.plt_stubs(img,m.text_end,ue_region.ALLOCATE)
print("AllocateAddressRegion PLT",*[hex(x) for x in sorted(stubs)],flush=True)
calls=[]
for a in range(0x87cb200,0x87cb350,4):
    w=struct.unpack_from("<I",img,a)[0]
    if w>>26!=0x25: continue
    dest=a+(((w&0x3ffffff)^0x2000000)-0x2000000)*4
    if dest in stubs:
        result,why=ue_region.size_store(img,a,0x87cb200,md)
        calls.append({"call":hex(a),"size_store":result,"reason":why})
print("REGION MATCHES",json.dumps(calls),flush=True)
# Locate allocator references, including ADRP + ADD and GOT-backed references.
vt=0xd779bb8
rel=ue_malloc.relocated(img)
got={a for a,v in rel.items() if v==vt}
targets={vt,*got}
pages={v&~0xfff for v in targets}
word=lambda a:struct.unpack_from("<I",img,a)[0]
hits=[]
for match in re.finditer(rb"[\x90\x91\xb0\xb1\xd0\xd1\xf0\xf1]",img[:m.text_end]):
    a=match.start()-3
    if a<0 or a%4:continue
    w=word(a)
    if not ue_malloc.is_adrp(w):continue
    page=ue_malloc.adrp_page(w,a)
    if page not in pages:continue
    reg=w&31
    for q in range(a+4,min(a+48,m.text_end),4):
        v=word(q)
        if (v>>5)&31!=reg:continue
        # ADD immediate or LDR unsigned 64-bit offset.
        if v&0xffc00000==0x91000000: addr=page+((v>>10)&0xfff)
        elif v&0xffc00000==0xf9400000: addr=page+(((v>>10)&0xfff)*8)
        else:continue
        if addr in targets:
            hits.append((a,q,addr));break
print("ALLOCATOR VTABLE",hex(vt),"GOT SLOTS",len(got),"CODE REFERENCES",len(hits),flush=True)
for a,q,addr in hits[:80]:
    dis(f"allocator ref {a:#x} -> {addr:#x}",img,max(0,a-16),min(m.text_end,q+48))
print("SDK OBSERVATIONS",flush=True)
for line in (tmp/"patched_v0/sdk.obs.tsv").read_text().splitlines():
    if re.search("region|alloc",line,re.I):print(line,flush=True)
print("AUDIT COMPLETE — no IPA or shader library modified.",flush=True)
