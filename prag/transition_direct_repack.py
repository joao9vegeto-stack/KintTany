"""Two-kernel transition candidate, preserving Consolidation #3 native host and all other resources."""
import hashlib,json,os,plistlib,shutil,struct,subprocess,zipfile
from pathlib import Path
from perf_relink import sha256,member_hash,assert_guest_pages_identical

T=Path(os.environ["RUNNER_TEMP"])
B="Payload/DmIOS.app/"
CHAIN="17dcc21b8f59"
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
KEYS={"12a52b683eec95c1","a39d5e8748386dea"}
SOURCE=52024143200
HEAD=struct.Struct("<8sQQQ")
ENT=struct.Struct("<QQIHBB")
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def log(n,s):print(f"[NextGen transition direct {n}/6] {s}",flush=True)
def command(*a,cwd=None):subprocess.run(list(map(str,a)),cwd=cwd,check=True)
def digest(b):return hashlib.sha256(b).hexdigest()
def parse(p):
    with p.open("rb") as f:
        magic,end,size,count=HEAD.unpack(f.read(HEAD.size))
        need(magic==b"DMROMFS1" and count>1 and HEAD.size<=end and end+size==p.stat().st_size and count*ENT.size<=size,"Invalid shader image")
        f.seek(end);idx=f.read(size)
    entries={}
    root=ENT.unpack_from(idx,0)
    need(root[4]==0 and root[0]+root[1]<=count,"Invalid shader root")
    for i in range(root[0],root[0]+root[1]):
        a,b,n,l,k,flags=ENT.unpack_from(idx,i*ENT.size)
        start=count*ENT.size+n
        need(start+l<=len(idx),"Invalid name")
        name=idx[start:start+l].decode()
        need(name not in entries,"Duplicate image file")
        if k:need(HEAD.size<=a and a+b<=end,"Invalid file span")
        entries[name]=(i,a,b,n,l,k,flags)
    return end,count,idx,entries
def data(p,entry):
    with p.open("rb") as f:
        f.seek(entry[1]);b=f.read(entry[2])
    need(len(b)==entry[2],"Short image member")
    return b
def prefix_hash(p,end):
    h=hashlib.sha256()
    with p.open("rb") as f:
        f.seek(HEAD.size);n=end-HEAD.size
        while n:
            b=f.read(min(n,8<<20));need(b,"Short image");h.update(b);n-=len(b)
    return h.hexdigest()

def main():
    need(os.environ["GITHUB_REF"]=="refs/heads/Prag2iOS","Wrong branch")
    base=T/"poll-base";ports=T/"poll-metal";sources=T/"poll-source"
    ipas=list(base.glob("*.ipa"));need(len(ipas)==1,"Wrong source IPA count")
    src=ipas[0];old=json.loads((base/"build-report.json").read_text())
    need(str(old["run_id"])==str(SOURCE) and old["shader_chain"]==CHAIN and old["ipa_sha256"]==sha256(src) and old["github_sha"]=="39375a4a4196d5939933863a0ab6e86a9bb99dd3" and old["restore"]["compiled_count"]==70 and old["restore"]["blocked_count"]==0 and old["icon_restored_from_run"]==50260532233,"Base identity mismatch")
    report=json.loads((ports/"transplant-report.json").read_text())
    original=json.loads((sources/"transplant-report.json").read_text())
    need(report["chain"]==CHAIN and report["engine_pin"]==PIN and report["base_run"]==original["base_run"]==SOURCE,"Wrong port chain")
    need({k for k,v in report["kernels"].items() if "compiled_sha256" in v}==KEYS,"Wrong compiled kernel set")
    for k in KEYS:
        m=report["kernels"][k];o=original["kernels"][k]
        need(m["status"]=="direct_scheduler_candidate" and m["candidate_sha256"]==o["candidate_sha256"] and m["reflection_sha256"]==o["reflection_sha256"],"Wrong candidate provenance "+k)
        need(sha256(sources/(k+".candidate.metal"))==m["candidate_sha256"] and sha256(sources/(k+".reflection.json"))==m["reflection_sha256"],"Source digest mismatch "+k)
        need(sha256(ports/(k+"_b.metallib"))==m["compiled_sha256"],"Compiled digest mismatch "+k)
        need(old["restore"]["kernels"][k]["source_sha256"]==m["original_sha256"] and old["restore"]["kernels"][k]["reflection_sha256"]==m["reflection_sha256"],"Original consolidated kernel provenance "+k)
    log(1,"Verified Consolidation #3 and two direct traversal candidate hashes")
    stage=T/"poll-stage";stage.mkdir();app=stage/B
    with zipfile.ZipFile(src) as z:
        z.extractall(stage)
        for zi in z.infolist():
            mode=(zi.external_attr>>16)&0o777
            if mode:(stage/zi.filename).chmod(mode)
    exe=app/"DmIOS";orig=T/"poll-original-exe";shutil.copy2(exe,orig)
    from nextgen_compat import audit
    audit(orig,True)
    ent=T/"poll-entitlements.plist"
    res=subprocess.run(["codesign","-d","--entitlements",":-",str(exe)],capture_output=True,check=True)
    plistlib.loads(res.stdout);ent.write_bytes(res.stdout)
    rel=B+"msl/b-"+CHAIN+".img";img=stage/rel
    need(sha256(img)==old["shader_image_sha256"],"Original shader image digest mismatch")
    end,count,idx,entries=parse(img);prefix=prefix_hash(img,end)
    changes={};newidx=bytearray(idx);off=end
    fields=("chain","key","stage","entry","bindings","threadgroup_size","loop_sites","c1","drv_reads")
    for k in sorted(KEYS):
        name=k+"_b.metallib";refl=k+"_b.json"
        m=report["kernels"][k]
        r=json.loads(data(img,entries[refl]));ref=json.loads((sources/(k+".reflection.json")).read_text())
        need(all(r.get(f)==ref.get(f) for f in fields),"Packaged reflection differs: "+k)
        e=entries[name];i,a,b,n,l,kind,flags=e
        need(kind==1 and flags==0,"Not intact library")
        before=data(img,e);after=(ports/name).read_bytes()
        need(before[:4]==after[:4]==b"MTLB" and before!=after,"Bad replacement "+k)
        need(digest(before)==old["restore"]["kernels"][k]["compiled_sha256"],"Packaged original library differs "+k)
        ENT.pack_into(newidx,i*ENT.size,off,len(after),n,l,kind,flags)
        changes[name]={"before_sha256":digest(before),"after_sha256":digest(after),"offset":off,"bytes":len(after)}
        off+=len(after)
    log(2,"Actual packaged reflection and original library matched both candidates")
    with img.open("r+b") as f:
        f.seek(end)
        for name in sorted(changes):f.write((ports/name).read_bytes())
        f.write(newidx);f.truncate();f.seek(0);f.write(HEAD.pack(b"DMROMFS1",off,len(newidx),count))
    nend,ncount,nidx,nentries=parse(img)
    need(ncount==count and nend==off and set(entries)==set(nentries) and prefix_hash(img,end)==prefix,"Unrelated image data changed")
    for name,e in entries.items():
        if name in changes:
            need(digest(data(img,nentries[name]))==changes[name]["after_sha256"],"Replacement readback failed")
        else:need(nentries[name]==e,"Unrelated entry changed "+name)
    log(3,"Two libraries replaced in packed image; every other entry and original data region preserved")
    # Do not change settings, app icon, host code or other shader libraries.
    command("codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
    command("codesign","--verify","--strict",app)
    assert_guest_pages_identical(orig,exe)
    signed=audit(exe,True)
    changed={rel,B+"DmIOS"}
    for p in (app/"_CodeSignature").rglob("*"):
        if p.is_file():changed.add(p.relative_to(stage).as_posix())
    log(4,"Native guest code unchanged; original icon preserved; signature verified")
    out=T/"prag-output";out.mkdir()
    dst=out/("Prag2iOS-NextGen-Transition-"+os.environ["GITHUB_SHA"][:8]+".ipa")
    shutil.copyfile(src,dst)
    command("zip","-q","-6","-X",dst,*sorted(changed),cwd=stage)
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b:
        aa={i.filename:i for i in a.infolist()};bb={i.filename:i for i in b.infolist()}
        need(set(bb)==set(aa)|changed,"Unexpected ZIP entries")
        for n,i in aa.items():
            if n in changed or i.is_dir():continue
            j=bb[n];need((i.CRC,i.file_size,i.compress_size,i.compress_type)==(j.CRC,j.file_size,j.compress_size,j.compress_type),"Unrelated IPA entry changed: "+n)
            need(member_hash(a,n)==member_hash(b,n),"Unrelated IPA member digest mismatch")
        for n in changed:need(member_hash(b,n)==sha256(stage/n),"Modified ZIP member verification failed: "+n)
        need(b.testzip() is None,"CRC failure")
    log(5,"IPA verified; all unchanged members checked byte-for-byte")
    old.update(github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],source_run_id=SOURCE,source_ipa_sha256=old["ipa_sha256"],ipa_sha256=sha256(dst),ipa_size=dst.stat().st_size,shader_image_sha256=sha256(img),transition_direct=report,shader_recompile=False,selected_newly_compiled_kernels=sorted(KEYS),transition_shader_changes=changes,full_transplant_complete=False,device_validation=False,fps60_verified=False,recovery_profile="two-remaining-sdf-direct-candidates",signed_loader_audit=signed)
    (out/"build-report.json").write_text(json.dumps(old,indent=2)+"\n")
    log(6,"Transition candidate IPA ready: two persistent rings removed at source level; device validation pending")
if __name__=="__main__":main()
