"""Read-only inventory of the four original shader CAS shards."""
import collections,json,re,sqlite3,sys
from pathlib import Path
from shader_audit import read,sha
ROOT=Path(__file__).resolve().parent
KEYS=set("a39d5e8748386dea 99c378c3a1ca4c9f 07dcb2ed7a1c1a97 452dcabfa5aa121e 630acb587f05a52d 8c0a245ceb21cbe9 d47f4e6760c75574 0535f104d9df4ec2 5b0ef7fe965b8f52 9d46a215f4d1919d 254bb6c29584d73b f00d7da7c8199e2d 251426e9d44fd558 12a52b683eec95c1 8c48c7ffd257c63d".split())
KEYS.update("f3f89e18a283154f 073c9e978290edb1 4e19774dca88841c e33550dab5545458 28d6c217b845683c 9d5de89b049f5915 5f928576b60e7cdb 793f9fda6bb474f5 205cf5d1b3388936 af6a8f109df601a4 c8721a96f5a6c540 99c378c3a1ca4c9f a39d5e8748386dea 031d1e25a76c4934 ef3a71db72e75568 0c57ce0b84ce3db4 01d222d945150215 57ed63a58021e543 f18ee7ddd22e457d c5219cd1cccc1dea d435f00e0ef0d1c0 8845c0c5b836a9b8 0a93f0bb9bb09aed e5449207e16eed16 ba09a796b64ecb27 1498b268086b884f 8f15721d03e630d3 b23fe5c599378171 29f07c6fe6be49b3 0d75809f4c14e471 14688a1aecbce2a2 916eef99bc262be0 be7ea31358cd9e80 e3686766a0f288a2 d47f4e6760c75574 254bb6c29584d73b 851e7183c422dfba 72d3c326f8d2def3 9d46a215f4d1919d 0535f104d9df4ec2 5b0ef7fe965b8f52 f00d7da7c8199e2d 630acb587f05a52d 07dcb2ed7a1c1a97 8c0a245ceb21cbe9 452dcabfa5aa121e 892849d3bb55cf97 ecf354018ee2668d 83afc06cb3b4480b 9005f63ea94fea14".split())
KEYS.update("4e5a52556b5df27c 6a4ef3d43faddd0f 79bd6685741e4b9c b1bd0e8e0f7a027a b8a145564fa76a69 65c75dd6880398e0 82fddc6ed77d838d 862a42057c027ca8 c55bffa795e53541 f7c2fd1326ecf58c 54cac4fddc35a3cf 70d46bfc9e67fa09 a42d30d6137f9867 fec46dde5873ed0a 3d40d775cb1832b1 46b12402c42da9b8 92ffbaca346c70b0 dad51dfbe2f3edb4 f1b16a8ab9ff9b99 39521bb368a58828 c902294c4c85b234 0f9d239bbb488411 a88532b3a2bbc36f 38f5d7f0939babaa 95656724c5b02299".split())
# Run21 first genuine hang: newly observed graphics-cohort candidates.
KEYS.update("19645a275078a474 3279a6493842b7ef 56bcea249038a23f 8e8e9cf0375c85c4 a01bfd77a5cf2e39 a50826f812ba8ad6 aeb824d795d7b555 b9a987bafe2293b1 c5936d8f894e4770 c715893470217e34".split())
# Run22: the only observed recurring loop cap is a new 16x16 compute kernel.
KEYS.update("965043fe128ef98f".split())
from prag_visibility import EXPECTED, OTHER
KEYS.update(EXPECTED)
KEYS.update(OTHER)
from visibility_id import OPAQUE, MATERIAL_Z
KEYS.update((OPAQUE,MATERIAL_Z))
# Depth and MRT programs paired by indirect address in frames 1500/2100/2700.
PAIRED=set("00184aefa856e2f1 0043274b80707bdb 005650bf3a5c1138 0352b05849f6383c 0378a2fec9573850 1407398bf8cd8493 194891fd5ee70b07 1cc1cb1b68b2bc6c 26db20601ba745b6 2aa5482c51ee81eb 2d7131ee803f012d 373eff202347201c 3e926b8fade98eb6 42c918ad19cae9fa 43c349dd6be4ffd2 4719327a7da4450f 4ac67fde35fb5d96 4b3a90969d075ca2 4f5fcca6dce9b015 5692b8be4577a578 57155e5e5ffcfc2e 598352ef554ea583 5a81cea2db5e097f 6d891e6608f94c8b 6f9dda1229bee1ad 7e5222da5aacc005 7e62dad3989db0b6 8529dc29d3642be2 8b65e30b4c0be47c 8c33eb55e15482b3 8e5a3725ef8266cf 8f4e586936dc7109 95ae363942ee0ef2 97c41805d40abbc7 97e59616bac3f73c 980ba615dcc4fd4a a6c742f243c44e30 a6e40bc2a93c6889 a82a3dbed41e635c ab74d9f716b437ba b477762f0678d882 b553f8f27080b7d9 c79623269b94e1ce c907e79cd9511124 cc5568ac28295e75 d138995b4de6fe54 d4d57d767aeaae87 d66deb5e8cd3444b d6f11e430db1bc71 dae43ed7a5e4c037 dbfcd2cce0a18cc6 e585afe0f1015ab3 e9da73e5c875f811 eb060ac7a3d923d7 f08d5b3e942de4df fa4b8271a4208d0c fabce160de8ddba6".split())
KEYS.update(PAIRED)
# Run 45. Capture active compute programs upstream of the cluster lists,
# including the two independent 64-thread passes on either side of depth.
KEYS.update("""
0be0e552f40caf19 0e83e510e5317379 15cf20c56d6b0792 180dc69d67952d8a 19a6d66f9c89d1b0
1aeb111cb766cc01 2016ff88640a27bd 21e8012bd091e951 23d7d9035e6ae49a 26166d37ed56d6bb
2859df2e9f153476 3bc957e2739551e7 3c5dde027a045df7 3e63459c141f5450 41eaf0a7db8cc9d7
43fffd6d86c688f9 4a0f96cf46880dd3 4aa8fd56841ccbed 52794ff6409fc9a2 530731a2cbfc8ae8
5318516d206dba46 5e69d46d032943da 66230ec9aa3bba52 6f364b25e417234a 6f6843a198a0e091
7001efb08afb0114 77a54ac1576fdc2d 782e8acb3b830c9c 8393337ba9f843db 845cad29b8a61d04
88e4d042cfcc7272 89537c85bb110640 89bc30a87d851cd5 8c845a5bc612d58c 91ceb5ed8d419d12
91dc70802786de8a 927f6b9901a2638a 968e1014aad35e44 9a7544b6cdb3b1e1 9afa34b0c2072bfb
9cbd1ee02dae9f36 9cdd840f6ac5b746 a039a2d39477ee3a a0f7430381ea1bf5 a3e2523b5d6bf53d
a4521dc25a32ddca a4ef86385a6f565d a69f1f026b770b32 b06853e3786151b8 b0b8f2f4bf044490
bcf97686effbc81e bd6099f67fe921f4 be901ff2162995e4 bfc2118307977103 c00484788220fc63
c32c37e8a5ae7eca c8f5a992ec204a44 ccbf80ab4f3a7987 d39848dc81e1e4a9 d6a2981d26406444
dc35fa3d59083f60 ddbe985b7b252a16 e692b8b26ace5801 e8f8f167bb460126 eb5d72ed4abadf78
ed66ce1a12d4ac79 ef4ad01151918469 f0cb7fbfc411f868 f4bd58fc8cf1af9a f647c0b9d8d9e0be
fe7f746838916510 fff96be54768b379
""".split())
def main():
    base=Path(sys.argv[1]);out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
    h=json.loads((ROOT/"handoff.json").read_text())
    identity={k:h[k] for k in ("title_id","engine_pin","patch_id","source_sha256","work","romfs")}
    seen=set();counts=collections.Counter();rows=[];found=set();push_rows=[]
    for i in range(4):
        manifests=list((base/f"Prag2iOS-shard-{i}").rglob("manifest.json"))
        if len(manifests)!=1:raise RuntimeError("Expected one shard manifest")
        mf=manifests[0];m=json.loads(mf.read_text())
        if m["identity"]!=identity or m["shard"]["index"]!=i or m["shard"]["count"]!=4:raise RuntimeError("Wrong cache identity")
        if not re.fullmatch(r"cas-[a-f0-9]{12}\.db",m["file"]):raise RuntimeError("Wrong cache name")
        p=mf.parent/m["file"]
        if sha(p)!=m["sha256"]:raise RuntimeError("Cache digest mismatch")
        with sqlite3.connect(p.resolve().as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            db.execute("PRAGMA query_only=ON")
            for (name,) in db.execute("SELECT name FROM entry WHERE name LIKE 'index/%.json'"):
                match=re.fullmatch(r"index/([0-9a-f]{16})\.json",name)
                if not match:continue
                key=match[1]
                if key in seen:continue
                seen.add(key)
                meta=json.loads(read(db,name));d=meta["digest"]
                if not re.fullmatch(r"[0-9a-f]{64}",d):raise RuntimeError("Invalid digest")
                prefix=f"shader/{d}/"
                raw=read(db,prefix+f"ios/{key}_b.json")
                if raw is None:counts["missing_reflection"]+=1;continue
                refl=json.loads(raw);stage=refl.get("stage","unknown");counts[stage]+=1
                bindings=refl.get("bindings",[])
                raw_map=any(b.get("kind")=="gmem_map" for b in bindings)
                bases={b.get("off") for b in bindings if b.get("kind")=="sbuf_push"}
                recovered=set()
                for note in refl.get("notes",[]):
                    m=re.fullmatch(r"translator: gptr site (\d+): c24\[(\d+)\] \+(\d+)",note)
                    if m:
                        site,word,off=map(int,m.groups())
                        if raw_map and site<64 and word*4 in bases and word*4<=0xfff8 and off<=0xfff8:recovered.add((word*4,off))
                        else:counts["c24_pointer_unmatched"]+=1
                if recovered:
                    counts["c24_pointer_shaders"]+=1
                    counts["c24_pointer_"+stage]+=1
                    push_rows.append({"key":key,"stage":stage,"sources":sorted(recovered)})
                sites=refl.get("loop_sites",[]);flags=[]
                if sites:flags.append("guarded_loops")
                if stage=="cs" or key in KEYS:
                    source=read(db,prefix+f"mac/{key}_b.metal")
                    if source is not None:
                        s=source.decode("utf-8")
                        if re.search(r"atomic_fetch_or_explicit\([^\n]*,\s*0u,\s*memory_order_relaxed\)",s):flags.append("atomic_or_zero_review")
                        if "atomic_thread_fence(" in s:flags.append("device_fence")
                        if "threadgroup_barrier(" in s:flags.append("group_barrier")
                        if key in KEYS:
                            (out/f"{key}.metal").write_bytes(source)
                            (out/f"{key}.json").write_bytes(raw)
                    else:counts["missing_compute_or_candidate_source"]+=1
                for f in flags:counts[f]+=1
                if stage=="cs" or key in KEYS:rows.append({"key":key,"source":refl.get("source"),"stage":stage,"loop_sites":len(sites),"flags":flags,"local_size":refl.get("threadgroup_size"),"candidate":key in KEYS})
                if key in KEYS:found.add(key)
        print("Shard",i,"unique indexed",len(seen),flush=True)
    report={"indexed":len(seen),"expected_shader_map_entries":36779,"counts":dict(counts),"missing_candidates":sorted(KEYS-found),"classification_only":True,"compute_and_failure_candidates":rows}
    (out/"c24-pointer-audit.json").write_text(json.dumps(push_rows,indent=2)+"\n")
    import paired_shading
    paired_shading.validate(out)
    if not push_rows:raise RuntimeError("Expected original c24 pointer metadata")
    (out/"batch-audit.json").write_text(json.dumps(report,indent=2)+"\n")
    for key, expected in (EXPECTED | OTHER).items():
        if sha(out/f"{key}.metal") != expected: raise RuntimeError("Wrong visibility source "+key)
    from test_visibility44 import test
    test(out)
    import test_instance_clip, test_direct_vis
    test_instance_clip.run(out)
    test_direct_vis.run(out)
    print(json.dumps({k:v for k,v in report.items() if k!="compute_and_failure_candidates"},indent=2),flush=True)
if __name__=="__main__":main()
