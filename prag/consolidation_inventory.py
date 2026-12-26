"""Auditable migration ledger. Never infer semantic equivalence from an absent anchor."""
import hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
BASE="ac0cb7f2f4f2749fdefd799866516bd01a3b7337"
PIN="31ea80c6207815b4fdbff10bc79a8029ce73a188"
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def rows(name):
    x=json.loads((ROOT/name).read_text())
    if isinstance(x,dict):
        return [(p,*h) for p,hs in x.items() for h in hs]
    out=[]
    for r in x:
        if isinstance(r,dict):out.extend((r["path"],*h) for h in r["hunks"])
        elif len(r)==2:out.append(("dm/gfx/nvn/nvn_mtl.m",*r))
        else:out.append(tuple(r))
    return out
def audit(engine,out):
    out.mkdir(parents=True,exist_ok=True)
    assert subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==PIN
    cache={};entries=[]
    for f in ["va_sparse_patch.json","runtime_backports.json","exit_menu_patch.json","quality_neon.json","perf52_hunks.json","perf53_hunks.json","perf54_hunks.json","perf55_hunks.json","perf56_hunks.json","perf58_hunks.json","perf60_hunks.json","perf62_hunks.json"]:
        for i,(p,a,b) in enumerate(rows(f)):
            if p not in cache:cache[p]=(engine/p).read_text() if (engine/p).is_file() else ""
            t=cache[p];na=t.count(a);nb=t.count(b)
            state="upstream_exact_replacement" if nb==1 else "old_anchor_available" if na==1 else "review_required"
            entries.append({"id":f+":"+str(i),"path":p,"state":state,"before_sha256":sha(a),"after_sha256":sha(b),"anchor":a[:240],"before_count":na,"after_count":nb})
    # Preserve the complete first-parent lineage, not merely the last patch file.
    raw=subprocess.check_output(["git","-C",str(ROOT.parent),"log","--first-parent","--format=%H%x09%ad%x09%s","--date=iso-strict",BASE,"--","prag",".github/workflows/prag.yml"],text=True)
    (out/"legacy-commits.tsv").write_text("commit\tdate\tsubject\n"+raw)
    program=[]
    for p in sorted(ROOT.glob("*.py")):
        if p.name.startswith("nextgen") or p.name.startswith("consolidation"):continue
        s=p.read_text()
        program.append({"file":p.name,"sha256":sha(s),"doc":s.splitlines()[0][:200],"settings":sorted(set(re.findall(r'DM_[A-Z0-9_]{3,}',s)))})
    report={"baseline":BASE,"engine":PIN,"hunks":entries,"programs":program,"status_counts":{k:sum(e["state"]==k for e in entries) for k in sorted({e["state"] for e in entries})},"device_validated":False,"full_transplant_complete":False}
    (out/"migration-ledger.json").write_text(json.dumps(report,indent=2)+"\n")
    print("Historical source anchors:",len(entries),report["status_counts"],flush=True)
    print("Legacy patch modules:",len(program),"historical commits:",len(raw.splitlines()),flush=True)
    print("An available anchor is not an applied patch. A different anchor is not proof of obsolescence.",flush=True)
if __name__=="__main__":audit(Path(sys.argv[1]),Path(sys.argv[2]))
