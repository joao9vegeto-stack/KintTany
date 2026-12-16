"""Station incident audit: exact CAS sources, cross-run cohorts, candidate host fix.
Never modifies the production branch's backport list or emits a game IPA."""
import argparse, collections, hashlib, json, pathlib, re, subprocess, sys
P = pathlib.Path
ROOT = P(__file__).resolve().parent.parent
FIX = P(__file__).with_name("station_fixture.json")
PATCH = P(__file__).with_name("candidate_alias.json")
def load(p): return json.loads(p.read_text())
def write(p,v): p.write_text(json.dumps(v,indent=2)+"\n")
def replace(s,a,b):
    if s.count(a)!=1: raise RuntimeError("anchor mismatch: "+a[:120])
    return s.replace(a,b,1)
def prepare(engine,out):
    sys.path.insert(0,str(ROOT))
    import runtime_relink as rr
    rr.patch_runtime(engine,"Prag2iOS audit-only")
    source=engine/"dm/gfx/nvn/nvn_mtl.m"
    before=source.read_text()
    h=load(PATCH)
    after=before
    for a,b in h: after=replace(after,a,b)
    out.mkdir(parents=True,exist_ok=True)
    # Test the exact host function bodies, not an independently reimplemented algorithm.
    # The fixture models two distinct guest VAs sharing physical backing and an unrelated range.
    def fn(s,first,last):
        return s[s.index(first):s.index(last,s.index(first))]
    a=fn(before,"static int ubd_sbuf_addr_hit(uint64_t addr) {","static inline __attribute__((always_inline)) int ubd_conflict_b(")
    b=fn(after,"static int prag_ubd_range_hit(uint64_t lo, uint64_t hi) {","static inline __attribute__((always_inline)) int ubd_conflict_b(")
    stub=r'''
#include <stdint.h>
#include <stdio.h>
#define TARGET_OS_IPHONE 1
static int g_nubd=1;
static struct {uint64_t lo,hi;} g_ubd[2];
static int intersects(uint64_t a,uint64_t b,uint64_t c,uint64_t d){return a<d&&c<b;}
static int nvn_sparse_alias(uint64_t a,uint64_t b){return intersects(a,b,0x1000,0x2000);}
static int nvn_sparse_read_alias(uint64_t a,uint64_t b){return nvn_sparse_alias(a,b)||intersects(a,b,0x9000,0xa000);}
static int ubd_hits(uint64_t a,uint64_t b){for(int i=0;i<g_nubd;i++)if(intersects(a,b,g_ubd[i].lo,g_ubd[i].hi))return 1;return 0;}
static int mtl_pool_span(uint64_t a,uint64_t *lo,uint64_t *hi){*lo=a&~0xfffull;*hi=*lo+0x1000;return a!=0xdead;}
'''
    cases=r'''
int main(void){
  int fail=0;
  g_ubd[0].lo=0x1100;g_ubd[0].hi=0x1200;
  if(!ubd_sbuf_addr_hit(0x9100)){puts("FAIL physical reader vs virtual writer");fail++;}
  g_ubd[0].lo=0x9100;g_ubd[0].hi=0x9200;
  if(!ubd_sbuf_addr_hit(0x1100)){puts("FAIL virtual reader vs physical writer");fail++;}
  if(!ubd_sbuf_addr_hit(0x9100)){puts("FAIL direct overlap");fail++;}
  if(ubd_sbuf_addr_hit(0x5000)){puts("FAIL unrelated range");fail++;}
  if(!ubd_sbuf_addr_hit(0xdead)){puts("FAIL unknown span");fail++;}
  g_nubd=0;
  if(ubd_sbuf_addr_hit(0x9100)){puts("FAIL no pending update");fail++;}
  return fail?1:0;
}
'''
    results={}
    for name,body in (("baseline",a),("candidate",b)):
        c=out/(name+".c");c.write_text(stub+body+cases)
        exe=out/name
        subprocess.run(["cc","-std=c11","-Wall","-Wextra",str(c),"-o",str(exe)],check=True)
        p=subprocess.run([str(exe)],capture_output=True,text=True)
        results[name]={"rc":p.returncode,"output":p.stdout+p.stderr}
        print(name,results[name],flush=True)
    write(out/"alias-regression.json",results)
    if results["baseline"]["rc"]!=1 or "FAIL physical reader vs virtual writer" not in results["baseline"]["output"] or results["candidate"]["rc"]!=0:
        raise RuntimeError("Expected baseline failure and candidate pass not reproduced")
    source.write_text(after)
    write(out/"source-validation.json",{"baseline_sha256":hashlib.sha256(before.encode()).hexdigest(),"candidate_sha256":hashlib.sha256(after.encode()).hexdigest(),"production_hunks":sum(len(x["hunks"]) for x in load(ROOT/"runtime_backports.json")),"candidate_hunks":len(h),"device_validation":False})
def shaders(base,out):
    sys.path.insert(0,str(ROOT))
    import batch_shader_audit as batch
    f=load(FIX);a=set(f["run18"]["first_failed_keys"]);b=set(f["run20"]["first_failed_keys"])
    assert len(a)==79 and len(b)==89 and a<=b and set(f["run19"]["keys"])==a
    targets=b|set(f["run20"]["last_segment_keys"])|set(f["queue_keys"])|set(f["mesh_keys"])
    batch.KEYS.update(targets)
    sys.argv=[sys.argv[0],str(base),str(out)]
    batch.main()
    inventory=load(out/"batch-audit.json")
    missing=sorted(k for k in targets if not (out/(k+".json")).exists() or not (out/(k+".metal")).exists())
    write(out/"station-cohort.json",{"run18":len(a),"run20":len(b),"intersection":len(a&b),"new_in_run20":sorted(b-a),"missing":missing,"device_validation":False})
    rows=[]
    for key in sorted(targets-set(missing)):
        s=(out/(key+".metal")).read_text()
        j=load(out/(key+".json"))
        lines=s.splitlines()
        events=[]
        for n,line in enumerate(lines):
            if re.search(r"\b(?:atomic_\w+|dm_lg_go|threadgroup_barrier|simdgroup_barrier|dm_loop_site)\b",line):
                events.append({"line":n+1,"text":line.strip()})
        rows.append({"key":key,"stage":j.get("stage"),"chain":j.get("chain"),"local_size":j.get("threadgroup_size"),"bindings":j.get("bindings"),"loop_sites":j.get("loop_sites"),"events":events,"sha256":hashlib.sha256(s.encode()).hexdigest(),"source_lines":len(lines),"shared_failed_cohort":key in a})
    write(out/"station-shader-events.json",rows)
    if missing: raise RuntimeError("Missing station shader source/reflection: "+str(missing))
    print("Station cohort sources verified:",len(rows),flush=True)
def compile_sdf(src,out):
    sys.path.insert(0,str(ROOT))
    import run16_sdf as sdf
    out.mkdir(parents=True,exist_ok=True)
    p=src/(sdf.KEY+".metal");r=src/(sdf.KEY+".json")
    if (sdf.digest(p),sdf.digest(r))!=(sdf.SRC,sdf.REF): raise RuntimeError("SDF source identity changed")
    # Compare the actual original and Run20-patched SDF source. Do not disguise
    # an offline compile as a GPU runtime proof or invent a queue-counter fix.
    for label,body in (("original",p.read_text()),("run20",sdf.transform(p.read_text()))):
        m=out/(label+".metal");m.write_text(body)
        subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(m),"-o",str(out/(label+".air"))],check=True)
        subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(out/(label+".air")),"-o",str(out/(label+".metallib"))],check=True)
    write(out/"sdf-compile.json",{"original_and_run20_compiled":True,"site":10,"root_cause_proven":False,"device_validation":False})
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["host","shaders","sdf"])
    p.add_argument("source",type=P);p.add_argument("out",type=P)
    a=p.parse_args()
    {"host":prepare,"shaders":shaders,"sdf":compile_sdf}[a.mode](a.source,a.out)
