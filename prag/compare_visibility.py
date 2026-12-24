"""Compare GPU-completed visibility samples from visually identified good/bad frames.
No automatic inference that a sampled frame was visually correct.
Usage: python prag/compare_visibility.py log.txt --good 100 --bad 101
Without frame IDs print coverage and sampled frame numbers.
"""
import argparse, collections, json, re
from pathlib import Path

TAGS={"prag-vis","prag-input47","prag-cluster47","prag-direct45","prag-emit44","prag-empty48","prag-sort45","prag-vertex","prag-vbuf50","prag-material39","prag-uv41","prag-id44"}
LINE=re.compile(r"\[(prag-[\w]+)\]\s+F(\d+)(?:\s+P(\d+))?\s+(.*)")
FIELD=re.compile(r"\b([a-zA-Z_][\w]*)=([^\s]+)")
IGNORE={"cs","ps","mesh","indirect","ind","addr","backing","prev","first","xy","prev_tid"}

def parse(path):
    frames=collections.defaultdict(list)
    with Path(path).open(errors="replace") as f:
        for line in f:
            m=LINE.search(line)
            if not m or m[1] not in TAGS: continue
            fields=dict(FIELD.findall(m[4]))
            if not fields: continue
            key=fields.get("cs") or fields.get("ps") or fields.get("mesh") or fields.get("mode") or "-"
            # Indirect mesh logs use 'indirect mesh='; keep the shader key and label distinct.
            stage=m[1]+(" indirect" if m[4].startswith("indirect ") else "")
            frames[int(m[2])].append((stage,key,m[3],fields))
    return frames

def compare(frames, good, bad):
    if good not in frames or bad not in frames:
        raise ValueError("Both visually labelled frames must have sampled records")
    def groups(frame):
        g=collections.defaultdict(list)
        for stage,key,p,fields in frames[frame]:
            g[(stage,key)].append((p,fields))
        return g
    a,b=groups(good),groups(bad)
    results=[]
    for group in sorted(a.keys()|b.keys()):
        x,y=a.get(group,[]),b.get(group,[])
        # Compare field distributions; never assume pass or draw order matches across frames.
        def fields(rows):
            d=collections.defaultdict(collections.Counter)
            for _,row in rows:
                for k,v in row.items():
                    if k not in IGNORE:d[k][v]+=1
            return d
        u,v=fields(x),fields(y)
        diff={k:{"good":dict(u.get(k,{})),"bad":dict(v.get(k,{}))} for k in sorted(u.keys()|v.keys()) if u.get(k)!=v.get(k)}
        results.append({"stage":group[0],"shader":group[1],"good_records":len(x),"bad_records":len(y),"differences":diff})
    return {"good_frame":good,"bad_frame":bad,"comparison":"distributions, not proof of causation","groups":results}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("log");p.add_argument("--good",type=int);p.add_argument("--bad",type=int)
    a=p.parse_args();frames=parse(a.log)
    if (a.good is None)!=(a.bad is None):p.error("provide both --good and --bad")
    if a.good is None:
        result={"sampled_frames":sorted(frames),"records":sum(map(len,frames.values()))}
    else:result=compare(frames,a.good,a.bad)
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
