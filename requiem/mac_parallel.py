"""Hardware-aware Mac parallelism; no change to shader translation semantics."""
import json, os, signal, subprocess, sys, time
from pathlib import Path

def plan(cpus, memory_gib):
    # On small hosted ARM runners leave room for Xcode, translator and OS.
    # Moderate oversubscription of the finishing pool overlaps compiler waits.
    j=max(1,min(8,cpus))
    procs=max(1,min(8,cpus+1,int(max(1,memory_gib-2)/1.1)))
    return j,procs

def read_progress(work):
    p=work/"shader/progress.json"
    try:
        d=json.loads(p.read_text())
        return d
    except (OSError,ValueError):
        return {}

def stop(proc):
    if proc.poll() is not None:return
    try:os.killpg(proc.pid,signal.SIGINT)
    except ProcessLookupError:return
    try:proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        try:os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        proc.wait()

def compile_with_budget(engine,work,ipa,deadline):
    import psutil
    cpu=os.cpu_count() or 1
    ram=psutil.virtual_memory().total/2**30
    j,workers=plan(cpu,ram)
    print(f"Mac resources: {cpu} logical CPUs, {ram:.1f} GiB RAM; J={j}, DMSH_PROCS={workers}",flush=True)
    # Keep the Linux handoff unchanged and resume the same native compile cache.
    attempts=[(j,workers)]
    if workers>2:attempts.append((min(j,2),max(2,workers//2)))
    if workers>1:attempts.append((min(j,2),1))
    for attempt,(nj,np) in enumerate(attempts,1):
        if deadline-time.time()<600:return 124
        env=dict(os.environ,J=str(nj),DMSH_PROCS=str(np),PYTHONUNBUFFERED="1")
        print(f"Metal attempt {attempt}: J={nj}, DMSH_PROCS={np}",flush=True)
        log=work/"logs/dmsh_build.log"
        proc=subprocess.Popen([sys.executable,"-u",str(Path(__file__).with_name("mac_entry.py")),str(engine),str(work),str(ipa)],env=env,start_new_session=True)
        last=time.monotonic()
        samples=[]
        low_mem=0
        pressure_retry=False
        try:
            while proc.poll() is None:
                now=time.monotonic()
                if time.time()>=deadline:
                    print("Mac absolute deadline; preserving native cache",flush=True)
                    stop(proc);return 124
                if now-last>=60:
                    last=now
                    m=psutil.virtual_memory()
                    swap=psutil.swap_memory()
                    d=read_progress(work)
                    phase=d.get("step","preparation")
                    done=int(d.get("done",0) or 0)
                    if phase=="compiling":
                        if samples and done<samples[-1][1]:samples=[]
                        samples.append((now,done))
                        samples=[x for x in samples if now-x[0]<=900]
                    rate=(done-samples[0][1])/(now-samples[0][0]) if len(samples)>1 and phase=="compiling" else 0
                    low_mem=low_mem+1 if m.available<384*2**20 and swap.used>1024**3 else 0
                    print(f"[MAC PERF] CPU={psutil.cpu_percent()}% | available={m.available/2**30:.2f} GiB | swap={swap.used/2**30:.2f} GiB | {phase} {done}/{d.get('total','?')} | rolling={rate:.2f} shaders/s | J={nj} PROCS={np} | budget={(deadline-time.time())/60:.0f}m",flush=True)
                    if (work/"../requiem-shards").is_dir() and phase=="compiling" and int(d.get("total",0) or 0)>70000 and int(d.get("misses",0) or 0)>int(d["total"])*0.10:
                        print("Merged cache has too many real misses; stopping before duplicate build",flush=True)
                        stop(proc);return 65
                    if low_mem>=3 and attempt<len(attempts):
                        print("Sustained memory pressure: preserve cache and retry with fewer workers",flush=True)
                        pressure_retry=True;stop(proc);break
                time.sleep(2)
            rc=proc.wait()
        except BaseException:
            stop(proc);raise
        if rc==0:return 0
        try:
            with log.open("rb") as f:
                f.seek(max(0,log.stat().st_size-256*1024))
                tail=f.read().decode(errors="replace").lower()
        except OSError:tail=""
        retryable=pressure_retry or any(x in tail for x in ("a shader build worker process stopped","brokenprocesspool","out of memory","cannot allocate memory"))
        if not retryable or attempt==len(attempts):return rc if rc>0 else 1
        print("Retry using the existing shader CAS; no Linux stages rebuilt",flush=True)
    return 1

if __name__=="__main__":
    assert plan(3,7)==(3,4)
    assert plan(8,16)==(8,8)
    assert plan(2,4)==(2,1)
