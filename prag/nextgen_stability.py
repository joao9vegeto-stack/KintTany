"""Recover NextGen's iOS runtime without rebuilding its verified shader ABI.
The conservative profile is a diagnostic containment for #2664, not a claim
that the underlying persistent compute queue mismatch has been solved.
"""
import hashlib,json,os,plistlib,shutil,subprocess,zipfile
from pathlib import Path
from perf_relink import sha256,member_hash,assert_guest_pages_identical

CHAIN="17dcc21b8f59"
SOURCE_RUN=51961998274
SOURCE_COMMIT="dd5fb40a806fc59110d6aabd67542eb0e1eb9b8b"
ICON_RUN=51820635948
BUNDLE="Payload/DmIOS.app/"
T=Path(os.environ["RUNNER_TEMP"])
def need(ok,msg):
    if not ok: raise RuntimeError(msg)
def log(n,msg): print(f"[Prag2iOS NextGen recovery {n}/6] {msg}",flush=True)
def command(*args,cwd=None):
    subprocess.run(list(map(str,args)),cwd=cwd,check=True)
def get_ipa(folder):
    a=list(folder.glob("*.ipa"))
    need(len(a)==1,"Expected one source IPA: "+str(folder))
    return a[0]
def main():
    need(os.environ["GITHUB_REF"]=="refs/heads/Prag2iOS","Wrong branch")
    orig=T/"prag-nextgen-original"; icons=T/"prag-icon-original"
    src=get_ipa(orig); icon_src=get_ipa(icons)
    report=json.loads((orig/"build-report.json").read_text())
    iconreport=json.loads((icons/"build-report.json").read_text())
    need(report["shader_chain"]==CHAIN and str(report["run_id"])==str(SOURCE_RUN) and report["github_sha"]==SOURCE_COMMIT and report["ipa_sha256"]==sha256(src),"NextGen identity mismatch")
    need(str(iconreport["run_id"])==str(ICON_RUN) and iconreport["ipa_sha256"]==sha256(icon_src),"Icon source identity mismatch")
    log(1,"Both original IPA SHA-256 values verified")
    stage=T/"prag-recovery-stage"; stage.mkdir()
    app=stage/BUNDLE
    with zipfile.ZipFile(src) as z:
        need(BUNDLE+"DmIOS" in z.namelist() and BUNDLE+"msl/b-"+CHAIN+".img" in z.namelist(),"Wrong IPA payload")
        z.extractall(stage)
        # ZIP does not restore executable mode; retain original modes.
        for zi in z.infolist():
            p=stage/zi.filename; mode=(zi.external_attr>>16)&0o777
            if mode: p.chmod(mode)
    executable=app/"DmIOS"
    original_exe=T/"prag-original-executable";shutil.copy2(executable,original_exe)
    ent=T/"prag-entitlements.plist"
    res=subprocess.run(["codesign","-d","--entitlements",":-",str(executable)],capture_output=True,check=True)
    plistlib.loads(res.stdout);ent.write_bytes(res.stdout)
    log(2,"Native executable and entitlements preserved")
    changed=set()
    with zipfile.ZipFile(icon_src) as z:
        old=plistlib.loads(z.read(BUNDLE+"Info.plist"))
        infofile=app/"Info.plist";info=plistlib.loads(infofile.read_bytes())
        keys=("CFBundleIconName","CFBundleIcons","CFBundleIcons~ipad","CFBundleIconFiles","CFBundleIconFile")
        for key in keys:
            if key in old:info[key]=old[key]
            else:info.pop(key,None)
        names=[n for n in z.namelist() if n.startswith(BUNDLE+"PragIcon") and n.endswith(".png")]
        need(len(names)>=5 and old.get("CFBundleIcons"),"Original icon assets not present in Build 67")
        for n in names:
            p=stage/n;p.write_bytes(z.read(n));changed.add(n)
        infofile.write_bytes(plistlib.dumps(info));changed.add(BUNDLE+"Info.plist")
    log(3,"Exact original game icon restored from successful Build 67")
    f=app/"dm/launcher.json"; config=json.loads(f.read_text()); rows=config["settings"]
    by={x["env"]:x for x in rows}
    def row(k,v,label,note,options=None):
        if k not in by:
            obj={"env":k,"kind":"choice" if options else "toggle","label":label,"note":note,"default":v,"section":"Performance","level":"advanced"}
            if options:obj["options"]=options
            rows.append(obj);by[k]=obj
        else:by[k].update(default=v,label=label,note=note)
    row("DM_NVN_MTLQ2","0","Metal 4: fila compute independente","Desativado por padrão durante investigação do kernel persistente #2664.")
    row("DM_NVN_SB_FITS","0","Buffers: especialização por binding","0 conserva a verificação de limites; ativar somente para teste comparativo.")
    row("DM_NVN_UB_DEFER","0","Atualizações de buffers adiadas","0 grava em ordem; opção conservadora para o contador da fila de culling.")
    row("DM_NVN_DISPATCH_BARRIER","full","Ordem de compute","Completa para proteger dependências; otimizada somente para teste.",[["full","Completa"],["game","Otimizada"]])
    row("DM_NVN_BARRIER","full","Ordem de renderização","Completa durante investigação de tela preta.",[["full","Completa"],["game","Otimizada"]])
    row("DM_NVN_CUT","512","Segmentação de comandos","Evita excesso de submissões curtas.",[["64","64"],["128","128"],["256","256"],["512","512"]])
    row("DM_NVN_PASS_SPLIT","1024","Divisão de render passes","Reduz store/load intermediários.",[["256","256"],["512","512"],["1024","1024"]])
    for k,v in {"DM_OPMODE":"0","DM_PSO_PREBUILD":"1","DM_FRAMEGEN":"0","DM_HDR":"0","DM_PRESENT_UPSCALE":"off"}.items():
        if k in by:by[k]["default"]=v
    need("DM_OPMODE" in by and "DM_PSO_PREBUILD" in by,"Missing native launcher settings")
    need(len(by)==len(rows),"Duplicate launcher keys")
    f.write_text(json.dumps(config,ensure_ascii=False,indent=2)+"\n");changed.add(BUNDLE+"dm/launcher.json")
    log(4,"Recovery defaults: single queue, full ordering, immediate updates, prebuild, handheld, segmentation 512/1024")
    # Lock only the across-pass deferral limit; user can vary the other controls.
    env=app/"dm/env.txt"
    old_env=env.read_text() if env.exists() else ""
    controlled={"DM_NVN_UB_LAZY","DM_NVN_MTLQ2","DM_NVN_SB_FITS","DM_NVN_UB_DEFER","DM_NVN_DISPATCH_BARRIER","DM_NVN_BARRIER","DM_NVN_CUT","DM_NVN_PASS_SPLIT","DM_OPMODE","DM_PSO_PREBUILD","DM_FRAMEGEN","DM_HDR","DM_PRESENT_UPSCALE"}
    kept=[l for l in old_env.splitlines() if l.partition("=")[0].strip() not in controlled]
    env.write_text("\n".join(kept+["# NextGen recovery: no deferred uniform writes across pass boundaries","DM_NVN_UB_LAZY=0"])+"\n");changed.add(BUNDLE+"dm/env.txt")
    command("codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app)
    command("codesign","--verify","--strict",app)
    assert_guest_pages_identical(original_exe,executable)
    changed.add(BUNDLE+"DmIOS")
    for p in (app/"_CodeSignature").rglob("*"):
        if p.is_file():changed.add(p.relative_to(stage).as_posix())
    log(5,"Ad-hoc signature verified; original guest pages unchanged")
    out=T/"prag-output";out.mkdir()
    dst=out/("Prag2iOS-nextgen-recovery-"+os.environ["GITHUB_SHA"][:8]+".ipa")
    shutil.copyfile(src,dst)
    command("zip","-q","-9","-X",dst,*sorted(changed),cwd=stage)
    with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b:
        before={i.filename:i for i in a.infolist()};after={i.filename:i for i in b.infolist()}
        need(set(after)==set(before)|changed,"Unexpected ZIP members")
        for n,i in before.items():
            if n in changed or i.is_dir():continue
            j=after[n]
            need((i.CRC,i.file_size,i.compress_size,i.compress_type)==(j.CRC,j.file_size,j.compress_size,j.compress_type),"Unexpected resource change: "+n)
            need(member_hash(a,n)==member_hash(b,n),"Resource bytes changed: "+n)
        for n in changed:need(member_hash(b,n)==sha256(stage/n),"ZIP member mismatch: "+n)
        lib=BUNDLE+"msl/b-"+CHAIN+".img"
        shader_hash=member_hash(b,lib)
        need(shader_hash==member_hash(a,lib),"Shader library changed")
        need(b.testzip() is None,"IPA CRC failed")
    report.update(github_sha=os.environ["GITHUB_SHA"],run_id=os.environ["GITHUB_RUN_ID"],source_run_id=SOURCE_RUN,source_ipa_sha256=report["ipa_sha256"],ipa_sha256=sha256(dst),ipa_size=dst.stat().st_size,shader_image_sha256=shader_hash,shader_recompile=False,original_ipa_reused=True,icon_restored_from_run=ICON_RUN,recovery_profile="conservative-2664",loop_root_cause_verified=False,device_validation=False,fps60_verified=False,launcher_defaults={k:by[k]["default"] for k in controlled if k in by})
    (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
    log(6,"Recovery IPA verified; original NextGen shader image byte-identical")
if __name__=="__main__":main()
