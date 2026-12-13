"""Restore the device-tested Run 13 executable; retain Run 14 Metal overrides."""
import hashlib,json,os,plistlib,shutil,struct,subprocess,zipfile
from pathlib import Path
from gpu_repack import table,raw_hash,digest
from runtime_remaining_workers import assert_guest_pages_identical
TITLE="0400A58024718000"
P="Payload/DmIOS.app/"
EXE=P+"DmIOS"
CHAIN="7752ec7001b4"
TARGETS=("0d9d7953d2910767","f0fccfe78c982eda")
def fail(msg):
    raise RuntimeError(msg)
def verify_artifact(folder,run,sha,ipa_hash):
    p=folder/"Requiem2iOS.ipa"
    report=json.loads((folder/"build-report.json").read_text())
    assert report["project"]=="Requiem2iOS" and report["title_id"]==TITLE
    assert str(report["run_id"])==str(run) and report["github_sha"]==sha
    assert p.stat().st_size==int(report["ipa_size"]) and digest(p)==report["ipa_sha256"]==ipa_hash
    return p,report
def inspect_macho(path):
    """Validate file-relative chained fixups header and import/symbol bounds."""
    with path.open("rb") as f:
        hdr=f.read(32)
        magic,cpu,sub,typ,ncmds,cmdbytes,flags,res=struct.unpack("<IiiIIIII",hdr)
        size=path.stat().st_size
        assert magic==0xfeedfacf and cpu==0x0100000c and typ==2
        assert ncmds<10000 and 32+cmdbytes<=size
        cmds=f.read(cmdbytes); pos=0; cf=None; linkedit=None
        for _ in range(ncmds):
            cmd,sz=struct.unpack_from("<II",cmds,pos)
            assert sz>=8 and pos+sz<=len(cmds)
            if cmd==0x80000034:
                assert sz>=16 and cf is None
                cf=struct.unpack_from("<II",cmds,pos+8)
            if cmd==0x19 and cmds[pos+8:pos+24].rstrip(b"\0")==b"__LINKEDIT":
                linkedit=struct.unpack_from("<QQ",cmds,pos+40)
            pos+=sz
        assert pos==cmdbytes
        if cf is None:return {"chained_fixups":False,"file_size":size}
        off,nb=cf
        assert nb>=28 and off+nb<=size
        assert linkedit and off>=linkedit[0] and off+nb<=sum(linkedit)
        f.seek(off); data=f.read(nb)
        version,starts,imports,symbols,count,fmt,symfmt=struct.unpack_from("<7I",data)
        assert version==0 and 28<=starts<nb and 28<=imports<=symbols<=nb
        stride={1:4,2:8,3:16}.get(fmt)
        assert stride is not None, f"unknown imports format {fmt}"
        assert imports+count*stride<=symbols
        assert symfmt==0, f"unexpected compressed symbol format {symfmt}"
        for i in range(count):
            p=imports+i*stride
            name=(struct.unpack_from("<Q",data,p)[0]>>32) if fmt==3 else (struct.unpack_from("<I",data,p)[0]>>9)
            assert symbols+name<nb and data.find(b"\0",symbols+name)>=0
        return {"chained_fixups":True,"dataoff":off,"datasize":nb,"imports_count":count,"imports_format":fmt,"symbols_format":symfmt,"file_size":size}
def main():
    assert os.environ["GITHUB_REF"]=="refs/heads/Requiem2iOS"
    t=Path(os.environ["RUNNER_TEMP"]); out=t/"requiem-output";out.mkdir(exist_ok=True)
    work=t/"requiem-recovery";work.mkdir(exist_ok=True)
    p13,a=verify_artifact(t/"requiem-run13",49086073657,"4d8244206423283cc7efd587edca3a86a17f4ddc","c97351323f9ac018ff200da923ed8bd0dd5af13bbb2787385cac554f79e61932")
    p14,b=verify_artifact(t/"requiem-run14",49101125032,"04599d612b73d15fca3767b3672a7964f262899f","7e32e59694255e1e0f2f4a6efa54d22d42c07852a68f3de162694a068f9b9f74")
    mods={P+"msl/b-"+CHAIN+"/"+k+"_b.metallib" for k in TARGETS}
    stage=work/"stage";oldexe=work/"Run13-DmIOS";newexe=work/"Run14-DmIOS"
    with zipfile.ZipFile(p13) as z13,zipfile.ZipFile(p14) as z14,p13.open("rb") as f13,p14.open("rb") as f14:
        aa=table(z13);bb=table(z14)
        assert set(aa)==set(bb)
        assert plistlib.loads(z13.read(P+"Info.plist"))["DMTitleID"]==TITLE
        for n in aa:
            if n not in mods|{EXE}:
                assert raw_hash(f13,aa[n])==raw_hash(f14,bb[n]),n
        for z,p in ((z13,oldexe),(z14,newexe)):
            with z.open(EXE) as src,p.open("wb") as dst:shutil.copyfileobj(src,dst,16*1024*1024)
            p.chmod(0o755)
        good=inspect_macho(oldexe)
        try:bad=inspect_macho(newexe)
        except Exception as exc:bad={"validation_error":repr(exc)}
        print(json.dumps({"Run13":good,"Run14":bad},indent=2),flush=True)
        sections=assert_guest_pages_identical(oldexe,newexe)
        subprocess.run(["codesign","--verify","--strict",str(oldexe)],check=True)
        for n in mods:
            payload=z14.read(n);assert payload[:4]==b"MTLB"
            assert hashlib.sha256(payload).hexdigest()==b["shader_overrides"][n]["sha256"]
            target=stage/n;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(payload)
    dest=out/"Requiem2iOS.ipa";shutil.copyfile(p13,dest)
    subprocess.run(["zip","-q","-0","-X","-D",str(dest.resolve()),*sorted(mods)],cwd=stage,check=True)
    with zipfile.ZipFile(p13) as z13,zipfile.ZipFile(dest) as z,p13.open("rb") as f13,dest.open("rb") as fd:
        aa=table(z13);dd=table(z);assert set(aa)==set(dd)
        for n in aa:
            if n not in mods:assert raw_hash(f13,aa[n])==raw_hash(fd,dd[n]),n
            else:assert hashlib.sha256(z.read(n)).hexdigest()==b["shader_overrides"][n]["sha256"]
        with z.open(EXE) as f:assert hashlib.file_digest(f,"sha256").hexdigest()==digest(oldexe)
        assert z.testzip() is None
    report={**b,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":digest(dest),"ipa_size":dest.stat().st_size,"source_run_id":49086073657,"source_commit":a["github_sha"],"source_ipa_sha256":a["ipa_sha256"],"repack_revision":"restore-device-tested-executable-v12","build_identity":a["build_identity"],"shader_source_run_id":49101125032,"game_shaders_recompiled":0,"compiled_game_shaders":0,"executable_sha256":digest(oldexe),"run14_executable_sha256":digest(newexe),"macho_validation":{"run13":good,"run14":bad},"guest_sections_verified":sections,"default_segment_draws":256,"default_gpuprof":"every:300; min 80ms","device_validation":False,"notes":"Exact Run 13 executable and all other entries, except two verified Run 14 persistent-worker metallibs. No relink, signing or compilation. Launcher/log executable identity remains Run 13 intentionally. Device env DM_NVN_CUT=64 and DM_NVN_GPUPROF_MIN=25 reproduce Run 14 runtime defaults. LiveContainer loader test required; original failure may be an install-side Mach-O modification."}
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
