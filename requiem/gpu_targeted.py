#!/usr/bin/env python3
"""Targeted storage-buffer arithmetic hardening; retain original shader ABI."""
import hashlib,json,os,plistlib,random,shutil,subprocess,sys,tempfile,zipfile
from pathlib import Path
from gpu_repack import digest,table,raw_hash
ROOT=Path(__file__).resolve().parent
CHAIN="7752ec7001b4"
KEYS={
"ddbe985b7b252a16":("cc2f7b1cfca63dfd30ccf16d0ccd15edb6b6fb52e66154568ff2964a0c12a960","bdfac6522d9ad9d1f944cd46a96d02791ad8fd5e42f44e5fe1378df67518df91"),
"9cbd1ee02dae9f36":("7e27f90dd46c1df0080365a64450b2c92eb091d94c2d663a8cc3af138a1a866a","6854f4469e3d913d5322ee2d75c50f4307dd79a3572bebe7a3cc9a5c5c26cda0")}
def replace_once(s,old,new):
    if s.count(old)!=1: raise RuntimeError("Source anchor mismatch: "+old)
    return s.replace(old,new,1)

def guard(base,count):
    return f"""
    // Requiem: original byte-index arithmetic must not wrap. The host's
    // c27 table stores words before the binding and words in its backing buffer.
    ulong rq_before = ulong((*spvDescriptorSet0.cp_c27)._m0[0].z);
    ulong rq_total = ulong((*spvDescriptorSet0.cp_c27)._m0[0].w);
    if (rq_total <= rq_before) return;
    ulong rq_end = min((rq_total-rq_before)*4ul, 0x100000000ul);
    ulong rq_first = (ulong(as_type<uint>({base}))+4ul) & ~3ul;
    if (rq_first >= rq_end) return;
    ulong rq_capacity = 1ul + (rq_end-1ul-rq_first)/20ul;
    {count} = as_type<float>(uint(min(ulong(as_type<uint>({count})), rq_capacity)));
"""

def transform(key,s):
    if key=="ddbe985b7b252a16":
        anchor="    int _49 = as_type<int>(_46) + as_type<int>((*spvDescriptorSet0.cp_c24)._m0[0].x);"
        s=replace_once(s,anchor,"""    ulong rq_group = ulong(gl_WorkGroupID.x)+ulong(as_type<uint>((*spvDescriptorSet0.cp_c24)._m0[0].x));
    ulong rq_in_before=ulong((*spvDescriptorSet0.cp_c27)._m0[0].x);
    ulong rq_in_total=ulong((*spvDescriptorSet0.cp_c27)._m0[0].y);
    if (rq_in_total <= rq_in_before || rq_group*4ul+2ul >= rq_in_total-rq_in_before || rq_group*16ul+8ul > 0xfffffffful) return;
"""+anchor)
        anchor="    int _70 = -as_type<int>(_60);"
        s=replace_once(s,anchor,guard("_68","_56")+"    if (gl_LocalInvocationID.x >= as_type<uint>(_56)) return;\n"+anchor)
    elif key=="9cbd1ee02dae9f36":
        anchor="    int _64 = _62 * 12;"
        s=replace_once(s,anchor,"""    ulong rq_record=ulong(gl_WorkGroupID.x)*64ul+ulong(gl_LocalInvocationID.x)+ulong(uint(_56));
    ulong rq_in_before=ulong((*spvDescriptorSet0.cp_c27)._m0[0].x);
    ulong rq_in_total=ulong((*spvDescriptorSet0.cp_c27)._m0[0].y);
    if (rq_in_total <= rq_in_before || rq_record*3ul+2ul >= rq_in_total-rq_in_before || rq_record*12ul+8ul > 0xfffffffful) return;
"""+anchor)
        anchor="    int _76 = as_type<int>(_74) * 20;"
        s=replace_once(s,anchor,"""    // Match the guest's existing full-record range rejection without u32 wrap.
    ulong rq_count=ulong(as_type<uint>(_74));
    ulong rq_base=ulong(as_type<uint>(_70));
    ulong rq_guest_limit=ulong(as_type<uint>((*spvDescriptorSet0.cp_c24)._m0[16].z));
    if (!rq_count || rq_base >= rq_guest_limit || rq_base+4ul+(rq_count-1ul)*20ul >= rq_guest_limit) return;
"""+guard("_70","_74")+anchor)
    else: raise RuntimeError("Unexpected shader")
    return s

def selftest():
    # For valid, nonwrapping ranges, clipping removes only stores the original
    # per-store length check would have dropped. It does not invent a loop cap.
    rng=random.Random(20261212)
    for _ in range(10000):
        base=rng.randrange(0,2048); count=rng.randrange(0,3000)
        before=rng.randrange(0,512); total=before+rng.randrange(0,16000)
        first=(base+4)&~3; end=(total-before)*4
        cap=0 if first>=end else 1+(end-1-first)//20
        clipped=min(count,cap)
        assert [i for i in range(count) if before+(first+20*i)//4<total]==list(range(clipped))
        # Exact original unrolled writes for the first kernel (one lane).
        lane=rng.randrange(256); actual=[]; n=lane
        while count-n>768: actual.extend(n+j*256 for j in range(4));n+=1024
        if count-n>256: actual.extend([n,n+256]);n+=512
        if n<count: actual.append(n)
        assert actual==list(range(lane,count,256))
    assert 4+(0xffffffff-1)*20>0xffffffff
    print("10,000 randomized range/unroll cases passed",flush=True)

def main():
    selftest()
    if "--selftest" in sys.argv:return
    if os.environ["GITHUB_REF"]!="refs/heads/Requiem2iOS":raise RuntimeError("Wrong branch")
    t=Path(os.environ["RUNNER_TEMP"]); out=t/"requiem-output";out.mkdir(exist_ok=True)
    src_dir=t/"requiem-original";src=src_dir/"Requiem2iOS.ipa"
    old=json.loads((src_dir/"build-report.json").read_text())
    if (old["project"],old["title_id"],str(old["run_id"]),old["github_sha"])!=("Requiem2iOS","0400A58024718000","48952577267","48a0eb33430da7432e5f03e865dae995a0a1c00d"):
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
        report={**old,"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_size":dst.stat().st_size,"ipa_sha256":digest(dst),"source_run_id":48952577267,"source_commit":old["github_sha"],"source_ipa_sha256":old["ipa_sha256"],"repack_revision":"bounded-storage-index-v2","compiled_game_shaders":2,"original_shader_image_unchanged":True,"unchanged_compressed_sha256":verified,"shader_overrides":mods,"device_validation":False,"notes":"Experimental targeted hardening. Keep KK3 off and normal dispatch ordering. Persistent kernels and FSR3 remain open."}
        (out/"build-report.json").write_text(json.dumps(report,indent=2)+"\n")
        print(json.dumps(report,indent=2),flush=True)
if __name__=="__main__":main()
