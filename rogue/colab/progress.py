"""Human-readable stage progress; never invent a percentage."""
import contextlib, hashlib, shutil, time, threading, subprocess
from pathlib import Path

def say(message):
    print(f"[Rogue2iOS {time.strftime('%H:%M:%S')}] {message}",flush=True)

@contextlib.contextmanager
def stage(index,total,label):
    t=time.monotonic()
    say(f"[{index}/{total}] INÍCIO · {label}")
    try:yield
    except BaseException as e:
        say(f"[{index}/{total}] FALHOU · {label} · {time.monotonic()-t:.1f}s · {type(e).__name__}: {e}")
        raise
    else:say(f"[{index}/{total}] OK · {label} · {time.monotonic()-t:.1f}s")

def digest_pair(p):
    p=Path(p);size=p.stat().st_size
    sha=hashlib.sha256();md5=hashlib.md5();done=0;t=time.monotonic();last=0
    with p.open("rb") as f:
        while chunk:=f.read(8*1024**2):
            sha.update(chunk);md5.update(chunk);done+=len(chunk)
            now=time.monotonic()
            if done==size or now-last>=5:
                say(f"Hash {p.name}: {100*done/max(1,size):.1f}% | {done/2**20:.1f}/{size/2**20:.1f} MiB | {done/2**20/max(.01,now-t):.1f} MiB/s")
                last=now
    return sha.hexdigest(),md5.hexdigest()

def watch(cmd,label,folder,log=None):
    """Actual subprocess output plus elapsed time and disk usage heartbeat."""
    folder=Path(folder);t=time.monotonic();done=threading.Event()
    def heartbeat():
        while not done.wait(15):
            n=sum(p.stat().st_size for p in folder.rglob("*") if p.is_file() and not p.is_symlink()) if folder.exists() else 0
            say(f"{label} · {time.monotonic()-t:.0f}s · {n/2**20:.1f} MiB na pasta · livre {shutil.disk_usage(folder.parent).free/2**30:.1f} GiB")
    thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
    output=None
    try:
        if log:
            log=Path(log);log.parent.mkdir(parents=True,exist_ok=True);output=log.open("w",encoding="utf-8")
        with subprocess.Popen([str(x) for x in cmd],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace",bufsize=1) as proc:
            for line in proc.stdout:
                if output:output.write(line);output.flush()
                if line.strip():say(f"{label} | {line.strip()}")
            rc=proc.wait()
            if rc:raise subprocess.CalledProcessError(rc,cmd)
    finally:
        done.set();thread.join(timeout=2)
        if output:output.close()
