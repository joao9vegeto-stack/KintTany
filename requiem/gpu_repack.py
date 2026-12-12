#!/usr/bin/env python3
"""Requiem GPU compatibility repack, retaining the verified original IPA."""
import hashlib, json, os, plistlib, shutil, struct, subprocess, tempfile, zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SETTINGS={"DM_NVN_METALWA":"1","DM_NVN_DISPATCH_BARRIER":"full"}
TITLE="0400A58024718000"
def digest(p):
    with p.open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def table(z):
    items=z.infolist()
    if len({i.filename for i in items})!=len(items):
        raise RuntimeError("Duplicate archive entries")
    return {i.filename:i for i in items}

def raw_hash(f,i):
    f.seek(i.header_offset)
    header=f.read(30)
    if len(header)!=30 or header[:4]!=b"PK\x03\x04":
        raise RuntimeError("Invalid ZIP local header: "+i.filename)
    name_len,extra_len=struct.unpack_from("<HH",header,26)
    f.seek(name_len+extra_len,1)
    h=hashlib.sha256(); left=i.compress_size
    while left:
        block=f.read(min(left,64*1024**2))
        if not block: raise RuntimeError("Truncated ZIP entry: "+i.filename)
        h.update(block); left-=len(block)
    return h.hexdigest()

def repack(src,dst):
    with zipfile.ZipFile(src) as z:
        old=table(z)
        pl=[n for n in old if n.startswith("Payload/") and n.endswith(".app/Info.plist") and n.count("/")==2]
        if len(pl)!=1: raise RuntimeError("Expected one main app")
        prefix=pl[0].rsplit("/",1)[0]+"/"
        info=plistlib.loads(z.read(pl[0]))
        if info.get("DMTitleID")!=TITLE: raise RuntimeError("Wrong title ID")
        if any(n.lower().endswith("/romfs.img") for n in old): raise RuntimeError("Unexpected embedded RomFS")
        images=[n for n in old if n.startswith(prefix+"msl/") and n.endswith(".img")]
        if not images: raise RuntimeError("Missing Metal library image")
        executable=prefix+info["CFBundleExecutable"]
        if executable not in old: raise RuntimeError("Missing executable")
        entry=prefix+"dm/env.txt"
        before=z.read(entry).decode("utf-8") if entry in old else ""
        lines=[line for line in before.splitlines() if line.strip().split("=",1)[0] not in SETTINGS]
        lines += ["# Requiem GPU compatibility v1; Documents/env.txt may override.",
                  *[f"{k}={v}" for k,v in SETTINGS.items()]]
        payload=("\n".join(lines)+"\n").encode()
    shutil.copyfile(src,dst)
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/entry;p.parent.mkdir(parents=True);p.write_bytes(payload)
        subprocess.run(["zip","-q","-0","-X",str(dst.resolve()),entry],cwd=d,check=True)
    verified={}
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b,src.open("rb") as af,dst.open("rb") as bf:
        aa=table(a);bb=table(b)
        if set(bb)!=set(aa)|{entry}: raise RuntimeError("Repack changed entry list")
        if b.read(entry)!=payload: raise RuntimeError("Compatibility settings absent")
        for n,i in aa.items():
            if n==entry: continue
            j=bb[n]
            if (i.CRC,i.file_size,i.compress_size,i.compress_type,i.external_attr)!=(j.CRC,j.file_size,j.compress_size,j.compress_type,j.external_attr):
                raise RuntimeError("Entry metadata changed: "+n)
            ah=raw_hash(af,i);bh=raw_hash(bf,j)
            if ah!=bh: raise RuntimeError("Compressed bytes changed: "+n)
            if n==executable or n in images: verified[n]=ah
        if b.testzip() is not None: raise RuntimeError("Repack CRC error")
    print("Verified every unchanged compressed entry; shader image and executable identical.",flush=True)
    return verified

def main():
    h=json.loads((ROOT/"handoff.json").read_text())
    cfg=h["repack"]
    if os.environ["GITHUB_REF"]!="refs/heads/Requiem2iOS": raise RuntimeError("Wrong branch")
    temp=Path(os.environ["RUNNER_TEMP"])
    src_dir=temp/"requiem-original"; out=temp/"requiem-output";out.mkdir(exist_ok=True)
    src=src_dir/"Requiem2iOS.ipa"
    old=json.loads((src_dir/"build-report.json").read_text())
    if old["project"]!="Requiem2iOS" or old["title_id"]!=TITLE or old["github_sha"]!=cfg["source_commit"] or str(old["run_id"])!=str(cfg["source_run_id"]):
        raise RuntimeError("Source artifact provenance mismatch")
    if src.stat().st_size!=int(old["ipa_size"]) or digest(src)!=old["ipa_sha256"]:
        raise RuntimeError("Original IPA hash mismatch")
    dst=out/"Requiem2iOS.ipa"
    checked=repack(src,dst)
    new={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],
         "ipa_size":dst.stat().st_size,"ipa_sha256":digest(dst),"source_run_id":cfg["source_run_id"],
         "source_commit":cfg["source_commit"],"source_ipa_sha256":old["ipa_sha256"],
         "repack_revision":cfg["revision"],"runtime_env":SETTINGS,"unchanged_compressed_sha256":checked,
         "game_shader_recompiled":False,"device_validation":False}
    (out/"build-report.json").write_text(json.dumps(new,indent=2)+"\n")
    print(json.dumps(new,indent=2),flush=True)

if __name__=="__main__": main()
