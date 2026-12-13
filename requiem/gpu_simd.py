#!/usr/bin/env python3
"""Replace divergent SIMD key partition by a bounded, convergent equivalent."""
import hashlib,json,os,plistlib,random,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
from gpu_repack import digest,table,raw_hash
CHAIN="7752ec7001b4"
KEYS={"a9e2acadae148742":("4e6766b1d3136794f4201da5ce4ef6569cdbaf80d7fe4eaaf9ef0b791098a391","98d6b13e3719aea358f9bd0f0f15b014b76cd6ccb40d1751665e23bee4588b31")}
def transform(key,s):
    assert key in KEYS
    begin="    _584 = false;\n    uint _588 = dm_mwa_ballot(true, gl_SubgroupInvocationID).x;"
    end="    _736 = false;\n    int _738 = _732;"
    assert s.count(begin)==s.count(end)==1
    i=s.index(begin);j=s.index(end,i)
    original=s[i:j]
    assert original.count("dm_loop_site 1: main0")==1
    assert "as_type<int>(_189)" in original and "bool _670 = _668 != as_type<int>(_189);" in original
    assert "bool _730 = _716 != 0;" in original and "_732 = _622;" in original
    # No shared mutable work queue in this block: it partitions active lanes
    # by identical 32-bit keys, orders groups by their lowest lane and emits
    # total groups, the one-based group ordinal, and duplicate status.
    replacement="""    _584 = false;
    uint rq_lane = gl_SubgroupInvocationID;
    uint rq_key = as_type<uint>(_189);
    // Take the active mask once, before a uniform shuffle schedule.
    uint rq_active = uint((simd_vote::vote_t)simd_ballot(true));
    uint rq_first = rq_lane;
    for (uint rq_src = 0u; rq_src < 32u; ++rq_src)
    {
        if ((rq_active & (1u << rq_src)) != 0u)
        {
            uint rq_other = simd_shuffle(rq_key, ushort(rq_src));
            if (rq_other == rq_key) rq_first = min(rq_first, rq_src);
        }
    }
    // All active lanes reach this reduction; no divergent retry ballot.
    uint rq_leaders = simd_or(uint(rq_first == rq_lane) << rq_lane);
    int _732 = int(popcount(rq_leaders));
    int _728 = int(popcount(rq_leaders & ((1u << rq_first)-1u))) + 1;
    bool _734 = rq_first != rq_lane;
"""
    return s[:i]+replacement+s[j:]
def selftest():
    r=random.Random(20261212)
    for _ in range(50000):
        active=r.getrandbits(32)
        keys=[r.randrange(1<<r.randrange(0,7)) for i in range(32)]
        lanes=[i for i in range(32) if active>>i&1]
        groups={};ref={}
        for i in lanes:
            duplicate=keys[i] in groups
            if not duplicate:groups[keys[i]]=len(groups)+1
            ref[i]=(groups[keys[i]],duplicate)
        leaders={i:min(j for j in lanes if keys[i]==keys[j]) for i in lanes}
        mask=sum(1<<i for i,j in leaders.items() if i==j)
        assert mask.bit_count()==len(groups)
        assert all(ref[i]==((mask&((1<<leaders[i])-1)).bit_count()+1,i!=leaders[i]) for i in lanes)
    print("50000 randomized active-mask/key partition equivalence cases passed",flush=True)

def main():
    selftest()
    if "--selftest" in sys.argv:return
    if os.environ["GITHUB_REF"]!="refs/heads/Requiem2iOS":raise RuntimeError("Wrong branch")
    t=Path(os.environ["RUNNER_TEMP"]); out=t/"requiem-output";out.mkdir(exist_ok=True)
    src_dir=t/"requiem-original";src=src_dir/"Requiem2iOS.ipa"
    old=json.loads((src_dir/"build-report.json").read_text())
    if (old["project"],old["title_id"],str(old["run_id"]),old["github_sha"])!=("Requiem2iOS","0400A58024718000","49031450137","2b9bdee86b16b6686b88c19abf83527ae3b9cff3"):
        raise RuntimeError("Wrong original IPA")
    if src.stat().st_size!=int(old["ipa_size"]) or digest(src)!=old["ipa_sha256"]:raise RuntimeError("IPA hash mismatch")
    audit=t/"requiem-audit"; patch=t/"requiem-shader-patch"; patch.mkdir(exist_ok=True)
    with zipfile.ZipFile(src) as z:
        entries=table(z)
        plist=[n for n in entries if n.startswith("Payload/") and n.endswith(".app/Info.plist") and n.count("/")==2]
        if len(plist)!=1:raise RuntimeError("Wrong bundle")
        prefix=plist[0].rsplit("/",1)[0]+"/"; info=plistlib.loads(z.read(plist[0]))
        if info["DMTitleID"]!="0400A58024718000":raise RuntimeError("Wrong title")
        image=prefix+"msl/b-"+CHAIN+".img"
        exe=prefix+info["CFBundleExecutable"]
        if image not in entries or exe not in entries:raise RuntimeError("Wrong shader image / executable")
    mods={};verified={}
    assert len(old.get("shader_overrides",{}))==2, "Expected both earlier overrides"
    with tempfile.TemporaryDirectory(dir=t) as td:
        stage=Path(td); replacements=[]
        for key,(source_hash,ref_hash) in KEYS.items():
            sources=list(audit.rglob(key+".mac.metal")); refs=list(audit.rglob(key+".ios.reflection.json"))
            if len(sources)!=1 or len(refs)!=1:raise RuntimeError("Missing exact audited source "+key)
            if digest(sources[0])!=source_hash or digest(refs[0])!=ref_hash:raise RuntimeError("Audit hash mismatch "+key)
            reflection=json.loads(refs[0].read_text())
            if reflection["chain"]!=CHAIN or reflection["key"]!=key+"_b" or reflection["stage"]!="cs":raise RuntimeError("ABI mismatch")
            source=transform(key,sources[0].read_text())
            msl=patch/(key+"_b.metal");msl.write_text(source)
            air=patch/(key+".air")
            member=prefix+"msl/b-"+CHAIN+"/"+key+"_b.metallib"
            if member in entries:raise RuntimeError("Original already has loose override")
            lib=stage/member;lib.parent.mkdir(parents=True,exist_ok=True)
            subprocess.run(["xcrun","-sdk","iphoneos","metal","-c","-O1","-mios-version-min=18.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(msl),"-o",str(air)],check=True)
            subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(lib)],check=True)
            with lib.open("rb") as f:
                if f.read(4)!=b"MTLB":raise RuntimeError("Invalid Metal library")
            mods[member]={"sha256":digest(lib),"source_sha256":digest(msl),"original_source_sha256":source_hash,"reflection_unchanged":True}
            replacements.append(member); shutil.copyfile(lib,patch/lib.name);air.unlink()
        dst=out/"Requiem2iOS.ipa";shutil.copyfile(src,dst)
        subprocess.run(["zip","-q","-0","-X","-D",str(dst.resolve()),*replacements],cwd=stage,check=True)
        with zipfile.ZipFile(src) as a,zipfile.ZipFile(dst) as b,src.open("rb") as af,dst.open("rb") as bf:
            aa=table(a);bb=table(b)
            if set(bb)!=set(aa)|set(replacements):raise RuntimeError("Unexpected ZIP entries")
            for n,i in aa.items():
                j=bb[n]
                if (i.CRC,i.file_size,i.compress_size,i.compress_type,i.external_attr)!=(j.CRC,j.file_size,j.compress_size,j.compress_type,j.external_attr):raise RuntimeError("Original ZIP metadata changed "+n)
                ah=raw_hash(af,i);bh=raw_hash(bf,j)
                if ah!=bh:raise RuntimeError("Original compressed payload changed "+n)
                if n in (image,exe):verified[n]=ah
            for n in replacements:
                if hashlib.sha256(b.read(n)).hexdigest()!=mods[n]["sha256"]:raise RuntimeError("Override mismatch")
            if b.testzip() is not None:raise RuntimeError("IPA CRC failure")
        report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_size":dst.stat().st_size,"ipa_sha256":digest(dst),"source_run_id":49031450137,"source_commit":old["github_sha"],"source_ipa_sha256":old["ipa_sha256"],"repack_revision":"convergent-simd-partition-v4","compiled_game_shaders":1,"original_shader_image_unchanged":True,"unchanged_compressed_sha256":verified,"shader_overrides":{**old["shader_overrides"],**mods},"device_validation":False,"notes":"Bounded SIMD partition equivalent on valid 32-lane subgroups. Other persistent kernels and FSR3 remain open; no on-device validation."}
        (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
