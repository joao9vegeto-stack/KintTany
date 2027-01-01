"""Publish measured timings of the real Metal run as workflow notices.

Numbers, guest code addresses and asset labels only: no game content."""
import re
from pathlib import Path
LOG=Path("build-ssss-host/first-frame-metal.log")
def select(text):
    lines=text.splitlines()
    prof=[l for l in lines if l.startswith("SSSS_PROFILE ")]
    frames=[l for l in lines if "d3d9 metal: frame " in l or l.startswith("SSSS_AV_WINDOW")]
    cost=[l for l in lines if l.startswith("SSSS_THREAD_COST")]
    dds=list(dict.fromkeys(l for l in lines if l.startswith("SSSS_EMB_ENTRY")))
    route=[l for l in lines if l.startswith("SSSS_DDS_ROUTE")]
    return [("profile",prof[-14:]),("frames",frames[-24:]),("threads",cost[-20:]),
            ("portrait sources",dds[-60:]),("portrait routes",route[-30:])]
def notices(text,limit=14000):
    out=[]
    for title,rows in select(text):
        if not rows:rows=["(none)"]
        body="\n".join(rows)[-limit:]
        for a,b in (("%","%25"),("\r",""),("\n","%0A")):body=body.replace(a,b)
        out.append(f"::notice title=SSSS {title}::{body}")
    return out
def self_test():
    s="SSSS_PROFILE tid=1 busy=50.0% | fn 00401000:9.0\nnoise\nSSSS_EMB_ENTRY id=1 name=a\nSSSS_EMB_ENTRY id=1 name=a\n"
    n=notices(s);assert len(n)==5 and "50.0%25" in n[0] and "noise" not in "".join(n) and n[3].count("EMB")==1
    assert not any("\n" in x for x in n)
    print("SSSS_PERF_REPORT_OK")
def main():
    try:
        for n in notices(LOG.read_text(errors="replace")):print(n,flush=True)
    except OSError as e:print("SSSS_PERF_REPORT_UNAVAILABLE",e,flush=True)
if __name__=="__main__":
    import sys
    self_test() if "--self-test" in sys.argv else main()
