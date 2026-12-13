#!/usr/bin/env python3
"""Build a bounded, external A19 Pro Metal 4 pipeline pack from the exact Run 6 IPA."""
import gzip, hashlib, json, os, re, shutil, subprocess, sys, zipfile
from pathlib import Path

SOURCE_RUN="49031450137"
SOURCE_SHA="2b9bdee86b16b6686b88c19abf83527ae3b9cff3"
SOURCE_IPA="f78b7a47ff7e681131f29c769b8ac0f3cdad080f901e80fa5e6091520f149b44"
PIN="924c55ab992f435b337d79b06f4272b6b472cb35"
CHAIN="7752ec7001b4"
TITLE="0400A58024718000"
BUNDLE="Payload/DmIOS.app/"
LIMIT=2048
CAP=2*1024**3
SUSPECTS=("ddbe985b7b252a16","9cbd1ee02dae9f36","0d9d7953d2910767","a9e2acadae148742","f0fccfe78c982eda","cc1baed32a8ed2e1","782e8acb3b830c9c","553260b1942d12f3")

def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def cmd(a,**kw):
    print("+",*map(str,a),flush=True)
    subprocess.run(list(map(str,a)),check=True,**kw)

def extract(z,name,p):
    p.parent.mkdir(parents=True,exist_ok=True)
    with z.open(name) as f,p.open("wb") as o:shutil.copyfileobj(f,o,16*1024**2)
    assert p.stat().st_size==z.getinfo(name).file_size

def key(raw):
    s=raw.split(b"\0",1)[0].decode("ascii",errors="ignore")
    m=re.fullmatch(r"([a-f0-9]{16})(?:_b[p]?)?",s)
    return m.group(1) if m else None

def manifest_keys(raw):
    pairs=[];computes=[]
    for line in raw.splitlines():
        c=line.split("\t")
        if len(c)<2:continue
        if c[0]=="C":
            k=key(c[1].encode())
            if k:computes.append(k+"_b")
        elif c[0]=="R":
            try:b=bytes.fromhex(c[1])
            except ValueError:continue
            if len(b)<52 or b[48]!=0 or b[49]!=1:continue
            v,f=key(b[:24]),key(b[24:48])
            if v and f:pairs.append((v,f))
    return list(dict.fromkeys(pairs)),list(dict.fromkeys(computes))

def main():
    assert os.environ["GITHUB_REF"]=="refs/heads/Requiem2iOS"
    t=Path(os.environ["RUNNER_TEMP"]); w=t/"requiem-pso-work";out=t/"requiem-pso-output";engine=t/"requiem-pso-engine"
    for p in (w,out,engine):p.mkdir(parents=True,exist_ok=True)
    src=t/"requiem-original"/"Requiem2iOS.ipa"
    old=json.loads((src.parent/"build-report.json").read_text())
    assert old["project"]=="Requiem2iOS" and old["title_id"]==TITLE and str(old["run_id"])==SOURCE_RUN and old["github_sha"]==SOURCE_SHA
    assert src.stat().st_size==int(old["ipa_size"]) and digest(src)==old["ipa_sha256"]==SOURCE_IPA
    image=w/("b-"+CHAIN+".img"); tables=w/"tables";tables.mkdir()
    overrides={}
    with zipfile.ZipFile(src) as z:
        extract(z,BUNDLE+"msl/"+image.name,image)
        for n in ("shader_pairs.tsv","pso_pairs.tsv","shader_map.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            member=BUNDLE+"dm/"+n
            if member in z.namelist():extract(z,member,tables/n)
        for k in SUSPECTS[:2]:
            member=BUNDLE+"msl/b-"+CHAIN+"/"+k+"_b.metallib"
            blob=z.read(member)
            assert hashlib.sha256(blob).hexdigest()==old["shader_overrides"][member]["sha256"]
            overrides[k+"_b.metallib"]=blob
    # Free disk for Apple's temporary compilation files.
    src.unlink()
    cmd(["git","init","-q",engine])
    cmd(["git","-C",engine,"fetch","--depth","1","https://github.com/seedds/nxnative.git",PIN])
    cmd(["git","-C",engine,"checkout","--detach","FETCH_HEAD"])
    assert subprocess.check_output(["git","-C",engine,"rev-parse","HEAD"],text=True).strip()==PIN
    sys.path.insert(0,str(engine/"dm/gfx/tools"));sys.path.insert(0,str(engine/"dm/tools"))
    import pso_offline as pso
    import shader_lib,romfs
    lib=shader_lib.view(image)
    manifests=[p for p in (tables/"pso_manifest.tsv.gz",tables/"pso_manifest.tsv") if p.is_file()]
    assert manifests
    known,compute=[],[]
    for m in manifests:
        a,b=manifest_keys(pso.read_manifest_text(m));known+=a;compute+=b
    known=list(dict.fromkeys(known));compute=list(dict.fromkeys([*compute,*[k+"_b" for k in SUSPECTS]]))
    paths=[tables/n for n in ("shader_pairs.tsv","pso_pairs.tsv") if (tables/n).is_file()]
    full=pso.read_pairs_files(paths)
    assert len(full)>100000
    # Prioritize actual recorded vertex/fragment pairs, then supplement with a bounded
    # prefix of the original ordered pair lists. Never claim coverage of all pairs.
    candidates=list(dict.fromkeys([*known,*full[:LIMIT*4]]))
    chosen=[];bases=[];seen=set()
    for i in range(0,len(candidates),256):
        if len(chosen)>=LIMIT:break
        group=candidates[i:i+256]
        eligible,_,_=pso.plan(lib,CHAIN,group,True)
        eligible_set={(v.removesuffix("_bp").removesuffix("_b"),f.removesuffix("_b")) for v,_,f,_ in eligible}
        for pair in group:
            if pair in eligible_set and pair not in seen and len(chosen)<LIMIT:
                chosen.append(pair);seen.add(pair)
    assert chosen, "No eligible render pairs"
    bases,_,_=pso.plan(lib,CHAIN,chosen,True)
    # Materialize only the needed libraries, with Run 6 loose overrides taking
    # precedence over the packed image. This avoids any ambiguity in image readers.
    folder=w/"selected"/("b-"+CHAIN);folder.mkdir(parents=True)
    names=set()
    for v,f in chosen:
        names.update((v+"_b.json",f+"_b.json"))
    for v,_,f,_ in bases:names.update((v+".metallib",f+".metallib"))
    for k in compute:names.update((k+".json",k+".metallib"))
    for name in sorted(names):
        dst=folder/name
        if name in overrides:dst.write_bytes(overrides[name]);continue
        try:
            with romfs.open(lib/name,"rb") as f,dst.open("wb") as o:shutil.copyfileobj(f,o)
        except OSError:dst.unlink(missing_ok=True)
    for k in SUSPECTS[:2]:
        name=k+"_b.metallib"
        assert (folder/name).read_bytes()==overrides[name]
    pairs=w/"priority_pairs.tsv";pairs.write_text("".join(f"{v}\t{f}\n" for v,f in chosen))
    manifest=w/"priority_compute.tsv";manifest.write_text("".join(f"C\t{k}\n" for k in compute))
    emptymap=w/"empty_map.tsv";emptymap.write_text("# compute selection comes from priority_compute.tsv\n")
    folderout=out/"pso_offline";folderout.mkdir()
    print(f"Priority archive: {len(chosen)} of {len(full)} recorded/available pairs; {len(compute)} candidate compute pipelines; target iOS 26.0 / g18p",flush=True)
    # Single job, bounded compiler batches; the archive is standalone, not an IPA.
    cmd([sys.executable,engine/"dm/gfx/tools/pso_offline.py","--msl",folder,"--pairs",pairs,"--manifest",manifest,"--shader-map",emptymap,"--depth","zero","--gpu","g18p","--platform","ios","--os-min","26.0","--batch-size","256","--jobs","1","--out",folderout,"--work",w/"compiler"])
    files=sorted(folderout.glob("applegpu_g18p*.mtl4a"))
    assert files and all(p.stat().st_size>0 for p in files)
    for p in files:
        with p.open("rb") as f:assert f.read(4)==b"\xcf\xfa\xed\xfe", "Not a Metal archive Mach-O"
    size=sum(p.stat().st_size for p in files)
    assert size<=CAP, f"Archive {size} exceeds the 2 GiB safety cap"
    # The selected pair list has its own stamp. Do NOT replace it with the full
    # game's stamp: the runtime must never infer 118k pairs are covered.
    assert (folderout/"prebuilt.tsv").read_text()==pso.stamp(CHAIN,True,pairs.read_bytes())
    archive_report=(folderout/"archive.tsv").read_text()
    report={"project":"Requiem2iOS","source_run_id":SOURCE_RUN,"source_ipa_sha256":SOURCE_IPA,"shader_chain":CHAIN,"gpu":"applegpu_g18p","os_min":"26.0","depth":"zero","all_game_pairs":len(full),"selected_pairs":len(chosen),"recorded_priority_pairs":len(set(chosen)&set(known)),"compute_candidates":len(compute),"archive_bytes":size,"partial_coverage":True,"device_validation":False,"archive_report":archive_report,"files":{p.name:{"size":p.stat().st_size,"sha256":digest(p)} for p in sorted(folderout.iterdir()) if p.is_file()}}
    (out/"pipeline-report.json").write_text(json.dumps(report,indent=2)+"\n")
    (out/"env-exemplo.txt").write_text("# Add to Documents/env.txt, keep your other settings.\nDM_PSO_BUNDLE=./pso_offline\nDM_PSO_PREBUILD=0\nDM_PSO_MTL4=1\n")
    (out/"LEIA-ME.txt").write_text("Feche o jogo. Copie a pasta pso_offline para Documents, ao lado de romfs.img. Adicione as tres linhas de env-exemplo.txt ao seu env.txt existente (nao apague outras configuracoes). Preserve os saves e pso_archive. Este pacote cobre apenas pares prioritarios e compute selecionados; outros serao feitos sob demanda. Se o Metal recusar o arquivo, remova DM_PSO_BUNDLE e mantenha DM_PSO_PREBUILD=0. Nao instale como IPA. Verifique a admissao e as contagens de archive hits no log.\n")
    print(json.dumps(report,indent=2),flush=True)

if __name__=="__main__":main()
