"""Extend the existing recovery pipeline without changing original game bytes."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent;ROOT=H.parent/"ssss-host"
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("AOT closure seam changed: "+a[:130])
    return s.replace(a,b,1)
shutil.copyfile(H/"discover.py",ROOT/"aot_discover.py")
p=ROOT/"native_recovery.py";s=p.read_text()
s=rep(s,"import integrate as I","import integrate as I\nfrom aot_discover import MAX_CLOSURE")
s=rep(s,'''    def recover(self,seed):
        if seed in self.known or seed in self.attempted or not self.code(seed):raise RuntimeError(f"Cannot recover target {seed:08x}")
        start=time.monotonic();q=collections.deque([seed]);pending=[];seen={seed}''','''    def recover(self,seed):
        return self.recover_many([seed])
    def recover_many(self,required,optional=()):
        # Required addresses are runtime evidence. Optional ones are ranked
        # relocated method pointers, not proof of a valid complete body.
        required=list(dict.fromkeys(a for a in required if a not in self.known))
        optional=list(dict.fromkeys(a for a in optional if a not in self.known and a not in required))
        if not required and not optional:return
        if any(not self.code(a) for a in required):raise RuntimeError("Required target is not executable")
        if len(required)+len(optional)>MAX_CLOSURE:raise RuntimeError("AOT root budget exceeded")
        start=time.monotonic();roots=required+optional
        q=collections.deque(roots);pending=[];seen=set(roots)
        mandatory=set(required)
        # A speculative rejection may be reconsidered if later observed at
        # runtime; do not treat an earlier speculative rejection as proof.
        self.attempted.difference_update(mandatory)
        print(f"SSSS_AOT_BATCH_START required={len(required)} optional={len(optional)}",flush=True)''')
s=rep(s,'''                body,deps=self.body(a);pending.append((a,body))
                for d in sorted(deps):
                    if d not in seen and d not in self.known and len(seen)<256:seen.add(d);q.append(d)''','''                body,deps=self.body(a)
                if a not in mandatory and ("AOT_UNSUPPORTED_INSTRUCTION" in body or "AOT_INVALID_FALLTHROUGH" in body):
                    self.rejected[f"{a:08x}"]="speculative body includes unsupported instruction/fallthrough"
                    continue
                pending.append((a,body))
                for d in sorted(deps):
                    if d not in seen and d not in self.known and len(seen)<MAX_CLOSURE:seen.add(d);q.append(d)''')
s=rep(s,'''            if len(self.attempted)%16==0:print(f"AOT recovery {len(seen)-len(q)}/{len(seen)} candidates | {len(pending)} lifted | {time.monotonic()-start:.1f}s",flush=True)''','''            if (len(seen)-len(q))%32==0:
                n=len(seen)-len(q);elapsed=time.monotonic()-start
                print(f"AOT discovery {n}/{len(seen)} ({100*n/max(1,len(seen)):.1f}%) | {len(pending)} lifted | {n/max(.01,elapsed):.1f}/s",flush=True)''')
s=rep(s,'''        for i in range(0,len(pending),16):compile_batch(pending[i:i+16],str(i//16))
        self.rounds.append({"seed":f"{seed:08x}","compiled":len(accepted),"elapsed_s":round(time.monotonic()-start,2)})
        if seed not in accepted:self.report();raise RuntimeError(f"Observed target {seed:08x} could not be compiled")''','''        for i in range(0,len(pending),32):
            compile_batch(pending[i:i+32],str(i//32))
            n=min(i+32,len(pending));elapsed=time.monotonic()-start
            print(f"AOT compile {n}/{len(pending)} ({100*n/max(1,len(pending)):.1f}%) | {len(accepted)} accepted | {elapsed:.1f}s elapsed",flush=True)
        self.rounds.append({"required":[f"{a:08x}" for a in required],"optional":len(optional),
                            "candidates":len(seen),"compiled":len(accepted),
                            "elapsed_s":round(time.monotonic()-start,2)})
        missing=mandatory-accepted
        if missing:self.report();raise RuntimeError("Observed targets could not be compiled: "+",".join(f"{a:08x}" for a in sorted(missing)))
        if not accepted:self.report();return''')
s=rep(s,'''        print(f"AOT_RECOVERY_OK seed={seed:08x} added={len(accepted)} total={len(actual)}",flush=True)''','''        print(f"SSSS_AOT_BATCH_OK added={len(accepted)} total={len(actual)} required={len(required)}",flush=True)
        for a in required:print(f"AOT_RECOVERY_OK seed={a:08x} added={len(accepted)} total={len(actual)}",flush=True)''')
p.write_text(s);compile(s,str(p),"exec")
p=ROOT/"smoke.py";s=p.read_text()
a='''    recovery.recover(0x004a7f10)
    if 0x0043c4e0 not in recovery.known:recovery.recover(0x0043c4e0)
    if 0x00416e80 not in recovery.known:recovery.recover(0x00416e80)'''
s=rep(s,a,'''    from aot_discover import OBSERVED,MAX_ROUNDS,discover
    import time
    start=time.monotonic()
    # The original archive identity and runtime evidence are checked before
    # discovery. Never replace an existing compiled entry.
    if not (O/"aot-discovery.json").exists():
        candidates=discover(recovery,O/"aot-discovery.json")
        recovery.recover_many(OBSERVED,candidates)
    else:
        recovery.recover_many(OBSERVED)''')
s=rep(s,"    for attempt in range(1,9):","    for attempt in range(1,MAX_ROUNDS+1):\n        if time.monotonic()-start>3000:raise RuntimeError('AOT startup wall-time budget exhausted')")
s=rep(s,"[startup {attempt}/8]","[startup {attempt}/{MAX_ROUNDS}]")
s=rep(s,"if attempt>=8:raise RuntimeError","if attempt>=MAX_ROUNDS:raise RuntimeError")
s=rep(s,"if target and attempt<8 and post","if target and attempt<MAX_ROUNDS and post")
s=rep(s,"if not match or attempt==8:","if not match or attempt==MAX_ROUNDS:")
# Avoid destroying earlier logs during a second validation after Metal recovery.
s=rep(s,'    binary=R/"ssss_startup_smoke"','''    binary=R/"ssss_startup_smoke"
    prior=O/"real-startup.json"
    if prior.exists():
        from datetime import datetime,timezone
        snapshot=O/("startup-prior-"+datetime.now(timezone.utc).strftime("%H%M%S%f"))
        snapshot.mkdir()
        for f in O.glob("real-startup*.log"):shutil.move(f,snapshot/f.name)
        for f in O.glob("init-unavailable*.json"):shutil.copyfile(f,snapshot/f.name)
        for name in ("real-startup.json","post-crt.json","native-recovery.json"):
            f=O/name
            if f.exists():shutil.copyfile(f,snapshot/name)''')
p.write_text(s);compile(s,str(p),"exec")
print("SSSS_AOT_CLOSURE_OVERLAY_APPLIED",flush=True)
