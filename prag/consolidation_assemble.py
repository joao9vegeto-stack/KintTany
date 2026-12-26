"""Build the current host and package the source-level restored cohort."""
import json,os,plistlib,shutil,subprocess,zipfile
from pathlib import Path
import nextgen as ng
from nextgen_poll_repack import parse,data,prefix_hash,HEAD,ENT
from perf_relink import sha256,member_hash,assert_guest_pages_identical
from nextgen_restore_host import patch
import consolidation_host as consolidation
from nextgen_compat import audit
T=Path(os.environ["RUNNER_TEMP"]);B="Payload/DmIOS.app/"
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def cmd(*a,cwd=None):subprocess.run(list(map(str,a)),cwd=cwd,check=True)
def main():
    source=T/"prag-restore-source";libs=T/"prag-restore-metal";old=T/"prag-build49"
    r=json.loads((libs/"restore-report.json").read_text())
    need(r["chain"]==ng.CHAIN and r["engine_pin"]==ng.PIN and r["compiled_count"]==r["source_count"],"Incomplete source consolidation")
    icon_src=list(old.glob("*.ipa"));need(len(icon_src)==1,"Missing original icon source")
    icon=T/"prag-original-icon.png"
    with zipfile.ZipFile(icon_src[0]) as z:icon.write_bytes(z.read(B+"PragIcon.png"))
    os.environ["DM_ICON"]=str(icon)
    host=ng.patch_host
    def patch_host():
        host();r["host_transplants"]=patch(ng.ENGINE,r)
        # Each materially different library set needs its own pipeline cache.
        p=ng.ENGINE/"dm/gfx/nvn/nvn_mtl.m"
        p.write_text(p.read_text().replace("17dcc21b8f59-restore1","17dcc21b8f59-consolidated3"))
        r["consolidated_host_groups"]=consolidation.apply(ng.ENGINE)
    ng.patch_host=patch_host
    # Single queue until the completion callback has been validated on iOS.
    ng.metal()
    report=json.loads((ng.OUT/"build-report.json").read_text())
    srcs=list(ng.OUT.glob("*.ipa"));need(len(srcs)==1,"Wrong new host output")
    src=srcs[0]
    stage=T/"prag-restore-stage";stage.mkdir();app=stage/B
    with zipfile.ZipFile(src) as z:
        z.extractall(stage)
        for zi in z.infolist():
            mode=(zi.external_attr>>16)&0o777
            if mode:(stage/zi.filename).chmod(mode)
    exe=app/"DmIOS";original=T/"prag-restore-native";shutil.copy2(exe,original)
    audit(exe,True)
    need((app/"Assets.car").is_file(),"Native Xcode icon missing")
    ent=T/"prag-restore-entitlements.plist"
    res=subprocess.run(["codesign","-d","--entitlements",":-",str(exe)],capture_output=True,check=True)
    plistlib.loads(res.stdout);ent.write_bytes(res.stdout)
    rel=B+"msl/b-"+ng.CHAIN+".img";img=stage/rel
    end,count,idx,entries=parse(img);prefix=prefix_hash(img,end);newidx=bytearray(idx);off=end;changes={}
    # Validate the actual packaged reflection as well as CAS provenance;
    # side variants must really exist and are never silently invented.
    fields=("chain","key","stage","entry","bindings","threadgroup_size","loop_sites","c1","drv_reads","mesh_stage","vertex_inputs","raster","entry_z","entry_object","entry_u")
    for name,k in sorted(r["targets"].items()):
        m=r["kernels"][k];p=libs/(k+"_b.metallib")
        need(sha256(p)==m["compiled_sha256"],"Candidate library hash")
        ref=json.loads((source/(k+".json")).read_text())
        packaged=json.loads(data(img,entries[k+"_b.json"]))
        need(all(ref.get(f)==packaged.get(f) for f in fields),"Packaged ABI mismatch "+k)
        need(name in entries,"Missing original library entry "+name)
        i,a,b,n,l,kind,flags=entries[name]
        need(kind==1 and flags==0,"Damaged base library")
        payload=p.read_bytes();need(payload[:4]==b"MTLB","Invalid library")
        ENT.pack_into(newidx,i*ENT.size,off,len(payload),n,l,kind,flags)
        changes[name]={"old_sha256":__import__("hashlib").sha256(data(img,entries[name])).hexdigest(),"new_sha256":m["compiled_sha256"],"size":len(payload),"offset":off}
        off+=len(payload)
    with img.open("r+b") as f:
        f.seek(end)
        for name,k in sorted(r["targets"].items()):f.write((libs/(k+"_b.metallib")).read_bytes())
        f.write(newidx);f.truncate();f.seek(0);f.write(HEAD.pack(b"DMROMFS1",off,len(newidx),count))
    ne,nc,ni,ee=parse(img)
    need(ne==off and nc==count and set(ee)==set(entries) and prefix_hash(img,end)==prefix,"Unexpected shader image changes")
    for n,e in entries.items():
        if n in changes:need(__import__("hashlib").sha256(data(img,ee[n])).hexdigest()==changes[n]["new_sha256"],"Replacement readback")
        else:need(ee[n]==e,"Unrelated image entry changed")
    changed={rel,B+"DmIOS"}
    # Restore exact game icon without old executable or shaders.
    icons=list(old.glob("*.ipa"));need(len(icons)==1,"Missing Build49 IPA")
    with zipfile.ZipFile(icons[0]) as z:
        infofile=app/"Info.plist";info=plistlib.loads(infofile.read_bytes());oldinfo=plistlib.loads(z.read(B+"Info.plist"))
        for key in ("CFBundleIconName","CFBundleIcons","CFBundleIcons~ipad","CFBundleIconFiles","CFBundleIconFile"):
            if key=="CFBundleIconFiles" and key not in info and key in oldinfo:info[key]=oldinfo[key]
        names=[n for n in z.namelist() if n.startswith(B+"PragIcon") and n.endswith(".png")]
        need(len(names)>=5 and oldinfo.get("CFBundleIcons"),"Original icon missing")
        for n in names:(stage/n).write_bytes(z.read(n));changed.add(n)
        infofile.write_bytes(plistlib.dumps(info));changed.add(B+"Info.plist")
    # Keep diagnostics conservative; restore settings user can vary.
    launcher=app/"dm/launcher.json";cfg=json.loads(launcher.read_text());rows={x["env"]:x for x in cfg["settings"]}
    defaults={"DM_NVN_MTLQ2":"0","DM_NVN_SB_FITS":"0","DM_NVN_UB_DEFER":"0","DM_NVN_DISPATCH_BARRIER":"full","DM_NVN_BARRIER":"full","DM_NVN_CUT":"256","DM_NVN_PASS_SPLIT":"512","DM_OPMODE":"0","DM_PSO_PREBUILD":"0","DM_FRAMEGEN":"0","DM_HDR":"0","DM_PRESENT_UPSCALE":"off"}
    for k,v in defaults.items():
        if k in rows:rows[k]["default"]=v
        else:
            row={"env":k,"kind":"toggle" if v in ("0","1") else "choice","label":k,"note":"Perfil de validação do transplante.","default":v,"section":"Performance","level":"advanced"}
            if row["kind"]=="choice":row["options"]=[[v,v]]
            cfg["settings"].append(row)
    # Smaller segments are a containment measure for the 516 ms GPU hang,
    # not proof that the offending shader is fixed. Keep full ordering as
    # the stable comparison point; allow A/B with upstream hazard tracking.
    for k,opts in {"DM_NVN_BARRIER":[["full","Completa"],["game","Otimizada"]],"DM_NVN_DISPATCH_BARRIER":[["full","Completa"],["game","Otimizada"]],"DM_NVN_CUT":[["64","64"],["128","128"],["256","256"],["512","512"]],"DM_NVN_PASS_SPLIT":[["256","256"],["512","512"],["1024","1024"]]}.items():
        for row in cfg["settings"]:
            if row["env"]==k:row.update(kind="choice",options=opts)
    launcher.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+"\n");changed.add(B+"dm/launcher.json")
    consolidation.launcher(launcher)
    env=app/"dm/env.txt";s=env.read_text() if env.exists() else ""
    fixed={"DM_NVN_MTLQ2":"0","DM_NVN_UB_LAZY":"0"}
    env.write_text("\n".join([l for l in s.splitlines() if l.partition("=")[0].strip() not in fixed]+[k+"="+v for k,v in fixed.items()])+"\n");changed.add(B+"dm/env.txt")
    cmd("codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
    cmd("codesign","--verify","--strict",app);assert_guest_pages_identical(original,exe)
    r["signed_loader_audit"]=audit(exe,True)
    for p in (app/"_CodeSignature").rglob("*"):
        if p.is_file():changed.add(p.relative_to(stage).as_posix())
    out=T/"prag-restore-output";out.mkdir();dst=out/("Prag2iOS-NextGen-Restore-"+os.environ["GITHUB_SHA"][:8]+".ipa")
    shutil.copyfile(src,dst);cmd("zip","-q","-6","-X",dst,*sorted(changed),cwd=stage)
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b:
        aa={x.filename:x for x in a.infolist()};bb={x.filename:x for x in b.infolist()}
        need(set(bb)==set(aa)|changed,"Unexpected IPA files")
        for n,i in aa.items():
            if n in changed or i.is_dir():continue
            j=bb[n];need((i.CRC,i.file_size,i.compress_size)==(j.CRC,j.file_size,j.compress_size) and member_hash(a,n)==member_hash(b,n),"Unrelated resource changed "+n)
        for n in changed:need(member_hash(b,n)==sha256(stage/n),"Modified member SHA")
        need(b.testzip() is None,"IPA CRC")
    report.update(ipa_sha256=sha256(dst),ipa_size=dst.stat().st_size,shader_image_sha256=sha256(img),restore=r,shader_changes=changes,full_transplant_complete=False,source_shader_cohort_complete=True,device_validation=False,fps60_verified=False,icon_restored_from_run=50260532233,remaining_host_review=["typed visibility pipeline specialization","mapped material budget","indirect snapshot retry","other legacy local performance/DRS settings"])
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("Restored IPA: ",dst,"; compiled shader keys",r["compiled_count"],"blocked",r["blocked_count"],flush=True)
if __name__=="__main__":main()
