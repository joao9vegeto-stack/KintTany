"""Linux-only NXNative preparation: stop at the first genuinely Mac-only operation."""
from pathlib import Path
import argparse, importlib.util, json, os, subprocess, sys, platform
ROOT=Path(__file__).resolve().parents[1]
C=json.loads((ROOT/"config.json").read_text())
class MacRequired(BaseException): pass
def instrumented_source(original):
    # Build and compile the telemetry-only patch without editing the upstream file.
    source = original.read_text()
    anchors = [("MOD = nso.cli_read(src)", "_sblade_trace('Reading NSO')\nMOD = nso.cli_read(src)"),
        ("PATCHES, PATCH_WHERE = load_patches()", "_sblade_trace('Loading build-specific rules')\nPATCHES, PATCH_WHERE = load_patches()"),
        ("LIQUID_SITES = fps_target.liquid_render_limit", "_sblade_trace('Scanning engine frame timing')\nLIQUID_SITES = fps_target.liquid_render_limit"),
        ("UE_CVARS, ue_cvar_why =", "_sblade_trace('Finding Unreal console variables')\nUE_CVARS, ue_cvar_why ="),
        ("UE_CALLS, UE_VT, UE_SLOT, UE_PUBLISH, ue_why =", "_sblade_trace('Analyzing Unreal allocator')\nUE_CALLS, UE_VT, UE_SLOT, UE_PUBLISH, ue_why ="),
        ("starts = sorted({pc for pc, _ in nso_code.fde_table(IMG) if pc < TEXT_END})", "_sblade_trace('Reading unwind/function tables')\nstarts = sorted({pc for pc, _ in nso_code.fde_table(IMG) if pc < TEXT_END})"),
        ("DATA_BLOCKS = nso_code.data_blocks(IMG, TEXT_END, md)", "_sblade_trace('Identifying non-code blocks')\nDATA_BLOCKS = nso_code.data_blocks(IMG, TEXT_END, md)"),
        ("ORDERED = set(exclusive_order_sites", "_sblade_trace('Scanning atomic/exclusive instructions')\nORDERED = set(exclusive_order_sites"),
        ("x18 = find_x18_words()", "_sblade_trace(f'Scanning x18; workers={WORKERS}, text={TEXT_END/2**20:.1f} MiB')\nx18 = find_x18_words()\n_sblade_trace(f'x18 scan complete: {len(x18)} sites')"),
        ("for o in (o for s, e in CODE_RANGES for o in range(s, e, 4)):", "_sblade_total_words = sum((e-s)//4 for s,e in CODE_RANGES)\nfor _sblade_i, o in enumerate(o for s, e in CODE_RANGES for o in range(s, e, 4)):\n    if _sblade_i % 524288 == 0: _sblade_trace(f'Instruction scan: {_sblade_i:,}/{_sblade_total_words:,} words ({100*_sblade_i/max(1,_sblade_total_words):.1f}%)')"),
        ("for fa, fb in funcs:\n    insl = disasm_fn(fa, fb)", "for _sblade_i, (fa, fb) in enumerate(funcs):\n    if _sblade_i % max(1,len(funcs)//100) == 0: _sblade_trace(f'Function analysis: {_sblade_i:,}/{len(funcs):,} ({100*_sblade_i/max(1,len(funcs)):.1f}%)')\n    insl = disasm_fn(fa, fb)"),
        ("    return [T for T in spin_heads[first::step] if spin_region(T, spin_cand[T])]", "    _heads = spin_heads[first::step]\n    _found = []\n    for _i, T in enumerate(_heads):\n        if _i % max(1,len(_heads)//10) == 0: _sblade_trace(f'Spin partition {first+1}/{step}: {_i:,}/{len(_heads):,} candidates')\n        if spin_region(T, spin_cand[T]): _found.append(T)\n    _sblade_trace(f'Spin partition {first+1}/{step}: {len(_heads):,}/{len(_heads):,} complete')\n    return _found"),
        ("spin_regions = find_spin_regions()", "_sblade_trace(f'Spin wait analysis: {len(spin_heads):,} candidate heads')\nspin_regions = find_spin_regions()"),
        ("os.makedirs(outdir, exist_ok=True)\nP = lambda ext:", "_sblade_trace('Writing rewritten binary and metadata')\nos.makedirs(outdir, exist_ok=True)\nP = lambda ext:")]
    anchors += [
        ("    return out\n# The x18 scan and the spin wait search", "    _sblade_trace(f'X18 done {lo} {hi}')\n    return out\n# The x18 scan and the spin wait search"),
        ("    words = set()\n    for found in in_parallel(x18_words, pieces):", "    _sblade_trace(f'X18 total {sum(hi-lo for lo,hi in pieces)}')\n    words = set()\n    for found in in_parallel(x18_words, pieces):"),
        ("    rmid_all |= rmid\nif far_into:", "    rmid_all |= rmid\n_sblade_trace(f'Function analysis: {len(funcs):,}/{len(funcs):,} (100.0%)')\nif far_into:"),
        ("# Take the instruction table per function, find the windows and jump tables", "_sblade_trace(f'Instruction scan: {_sblade_total_words:,}/{_sblade_total_words:,} words (100.0%)')\n# Take the instruction table per function, find the windows and jump tables"),
    ]
    for old, new in anchors:
        if source.count(old) != 1:
            raise RuntimeError('Rewrite telemetry anchor mismatch: ' + old[:80])
        source = source.replace(old, new, 1)
    return compile(source, str(original), 'exec')

def instrumented_worker():
    import time
    original = Path(os.environ['SBLADE_REWRITER']).resolve()
    code = instrumented_source(original)
    started = time.monotonic()
    def trace(message):
        print(f'[SBlade2iOS main +{time.monotonic()-started:.0f}s] {message}', flush=True)
    sys.path.insert(0, str(original.parent))
    globals().update(__file__=str(original), _sblade_trace=trace)
    exec(code, globals())

def run_rewrite_worker(builder, py, repo, src, tmp, m, logs, env):
    import threading, shutil, time
    workers = int(os.environ.get('SBLADE_REWRITE_WORKERS', '2')) if m == 'main' else 1
    if workers < 1 or workers > max(1, os.cpu_count() or 1):
        raise RuntimeError('SBLADE_REWRITE_WORKERS exceeds available CPU count or is invalid')
    logfile = logs / f'rewrite_{m}.log'
    if logfile.exists():
        shutil.copy2(logfile, logfile.with_suffix('.previous-' + str(time.time_ns()) + '.log'))
    logfile.write_text('')
    done = threading.Event()
    def follow():
        import re
        state = {'x18_total': 0, 'x18_done': 0, 'pieces': set(), 'spin_total': 0, 'spin': {}, 'last': {}, 'began': {}}
        def duration(seconds):
            seconds = max(0, int(seconds))
            h, rem = divmod(seconds, 3600)
            minutes, sec = divmod(rem, 60)
            return f'{h}:{minutes:02d}:{sec:02d}' if h else f'{minutes:02d}:{sec:02d}'
        def report(label, n, total, stamp):
            if total <= 0: return
            n = min(max(n, 0), total)
            pct = 100 * n / total
            if label not in state['began']:
                state['began'][label] = (stamp, n)
            t0, n0 = state['began'][label]
            elapsed = max(0, stamp - t0)
            last = state['last'].get(label)
            bucket = int(pct // 5)
            if last and (n <= last[2] or (bucket == last[0] and stamp-last[1] < 30)) and n != total: return
            if last and n == total and last[2] == n: return
            state['last'][label] = (bucket, stamp, n)
            eta = duration(elapsed * (total-n)/(n-n0)) if n > n0 and elapsed > 0 else 'calculando'
            if n == total: eta = '00:00'
            print(f'[SBlade2iOS] {m} | {label}: {pct:.1f}% ({n:,}/{total:,}) | {duration(elapsed)} | ETA {eta}', flush=True)
        def consume(line):
            match = re.search(r'\[SBlade2iOS main \+(\d+)s\] (.*)', line)
            if not match:
                if '[RED]' in line or 'Traceback (most recent call last)' in line:
                    print(f'[rewrite {m}] {line.rstrip()}', flush=True)
                return
            stamp, msg = int(match[1]), match[2]
            if msg == 'Reading NSO':
                state.update(x18_total=0, x18_done=0, pieces=set(), spin_total=0, spin={}, last={}, began={})
                print(f'[SBlade2iOS] {m} | Preparacao: percentual/ETA indisponiveis', flush=True)
            elif msg.startswith('X18 total '):
                state['x18_total'] = int(msg.split()[-1])
                report('Varredura x18 (bytes)', 0, state['x18_total'], stamp)
            elif msg.startswith('X18 done '):
                lo, hi = map(int, msg.split()[-2:])
                if (lo, hi) not in state['pieces']:
                    state['pieces'].add((lo, hi))
                    state['x18_done'] += hi-lo
                report('Varredura x18 (bytes)', state['x18_done'], state['x18_total'], stamp)
            elif msg.startswith('Spin wait analysis:'):
                state['spin_total'] = int(re.search(r'([\d,]+) candidate heads', msg)[1].replace(',', ''))
                report('Spin waits (candidatos)', 0, state['spin_total'], stamp)
            elif msg.startswith('Spin partition '):
                p = re.search(r'Spin partition (\d+)/(\d+): ([\d,]+)/([\d,]+)', msg)
                if p:
                    index = int(p[1])
                    count = int(p[3].replace(',', ''))
                    state['spin'][index] = max(count, state['spin'].get(index, 0))
                    report('Spin waits (candidatos)', sum(state['spin'].values()), state['spin_total'], stamp)
            elif msg.startswith(('Instruction scan:', 'Function analysis:')):
                p = re.search(r'([\d,]+)/([\d,]+)', msg)
                if p:
                    label = 'Instrucoes ARM64' if msg.startswith('Instruction') else 'Funcoes'
                    report(label, int(p[1].replace(',', '')), int(p[2].replace(',', '')), stamp)
            elif msg == 'Writing rewritten binary and metadata':
                print(f'[SBlade2iOS] {m} | Gravando binario e metadados', flush=True)
        with logfile.open(errors='replace') as log:
            while True:
                for line in log: consume(line)
                if done.wait(1):
                    for line in log: consume(line)
                    return
    follower = threading.Thread(target=follow, daemon=True)
    follower.start()
    try:
        print(f'[SBlade2iOS] Starting {m}: {workers} worker(s); one module at a time', flush=True)
        builder.proc_group.run_parallel(
            [m], 1,
            lambda m: [str(py), '-u', str(Path(__file__).resolve()), str(src[m]), str(tmp), m],
            lambda m: logfile,
            env=dict(env, DM_REWRITE_J=str(workers), PYTHONUNBUFFERED='1',
                     SBLADE_REWRITER=str(repo / 'dm/tools/patch_nso.py')), tool='patch_nso.py',
            on_done=lambda n: None,
        )
    finally:
        done.set()
        follower.join()

def install_rewrite_recovery(builder):
    """Adapt the existing per-module checkpoint guard to this exact upstream revision."""
    import inspect, shutil, time
    from reference import rewrite_guard as guard
    def recover(tmp, names, src, key, logs, tools):
        if tmp.is_dir() and not (tmp / guard.STATE).is_file():
            backup = tmp.with_name(tmp.name + '.recovery-' + str(time.time_ns()))
            shutil.copytree(tmp, backup)
            print('[SBlade2iOS] Original partial preserved:', backup, flush=True)
        return guard.prepare_partial(tmp, names, src, key, logs, tools)
    source = inspect.getsource(builder.rewrite)
    anchors = [
        ("tmp = out.with_name(out.name + '.partial'); rmtree(tmp); tmp.mkdir(parents=True); logs.mkdir(parents=True, exist_ok=True)",
         "tmp = out.with_name(out.name + '.partial'); logs.mkdir(parents=True, exist_ok=True)\n"
         "    cached = _sblade_recover(tmp, names, src, key, logs, repo / 'dm/tools')"),
        ("        proc_group.run_parallel(\n            names, cores,\n            lambda m: [str(py), str(repo / 'dm/tools/patch_nso.py'), str(src[m]), str(tmp), m],\n            lambda m: logs / f'rewrite_{m}.log',\n            env=rewrite_env, tool='patch_nso.py',\n            on_done=lambda done: PROG.set(done=done),\n        )",
         "        done = len(cached)\n"
         "        PROG.set(done=done)\n"
         "        for m in names:\n"
         "            if m in cached: continue\n"
         "            PROG.set(step='rewriting ' + m, done=done)\n"
         "            _sblade_run(py, repo, src, tmp, m, logs, rewrite_env)\n"
         "            _sblade_save(tmp, m, src[m], key)\n"
         "            done += 1\n"
         "            PROG.set(done=done)"),
    ]
    for old, new in anchors:
        if source.count(old) != 1:
            raise RuntimeError('Unexpected upstream rewrite; refusing to modify or erase partial data')
        source = source.replace(old, new, 1)
    builder.__dict__.update(_sblade_recover=recover, _sblade_save=guard.save_module,
                            _sblade_run=lambda *args: run_rewrite_worker(builder, *args))
    exec(compile(source, builder.rewrite.__code__.co_filename, 'exec'), builder.__dict__)
    print('[SBlade2iOS] Per-module recovery enabled; one module at a time, configurable worker count.', flush=True)

def run(engine, source, work):
    if platform.system()!="Linux" or sys.version_info<(3,12): raise RuntimeError("Linux Python 3.12+ required")
    engine,source,work=map(lambda x: Path(x).resolve(),(engine,source,work))
    assert subprocess.check_output(["git","-C",str(engine),"rev-parse","HEAD"],text=True).strip()==C["engine_pin"]
    sys.path.insert(0,str(ROOT))
    from engine_patch import apply
    apply(engine)
    os.environ.update(J="1",DMSH_PROCS="2",DM_RENDER_SCALE="1.0",DM_SHOW_FPS="1")
    for p in (engine/"scripts",engine/"dm/tools",engine/"dm/games",engine/"dm/gfx/tools"): sys.path.insert(0,str(p))
    import build_ipa_from_nsp as b
    instrumented_source(engine / 'dm/tools/patch_nso.py')
    install_rewrite_recovery(b)
    from checkpoint import rebind_decoded
    original_decode = b.decode_ue_shaders
    def restored_decode(repo, dirs, pkg_ver, patched, work, env, logs, g):
        rebind_decoded(b, repo, dirs, work)
        return original_decode(repo, dirs, pkg_ver, patched, work, env, logs, g)
    b.decode_ue_shaders = restored_decode
    print('[SBlade2iOS] Rewrite telemetry syntax and upstream anchors validated.', flush=True)
    # These upstream gates check Apple tooling; the Mac stage executes them unchanged.
    b.check_prereqs=lambda *a,**k: None
    b.check_metal=lambda *a,**k: None
    def stop(name):
        def boundary(*a,**kw): raise MacRequired(name)
        return boundary
    for name in ("build_mac_host","build_shaders","build_vk_shaders","build_gl_shaders"):
        if not hasattr(b,name): raise RuntimeError("Missing upstream stage "+name)
        setattr(b,name,stop(name))
    opts=[str(source),"--title-id",C["title_id"],"--package","v0","--platform","ios","--romfs","separate","--gpu","none","--language","pt-BR","--app-name","Stellar Blade","--work-dir",str(work),"--out",str(work/"not-built.ipa"),"--progress","lines"]
    (work/"linux-stage.json").unlink(missing_ok=True)
    try:
        b.main(b.parse_args(opts))
    except MacRequired as e:
        result={"stage":str(e),"patch_id":C["patch_id"],"engine_pin":C["engine_pin"],"title_id":C["title_id"],"package_version":"v0"}
        for p in (work/"extract/v0/RomFS.img",work/"extract/v0/ExeFS/main",work/"extract/v0/ExeFS/main.npdm",work/"profile"/C["title_id"]/"game.tsv",work/"patched_v0/main.patched.bin"):
            if not p.is_file() or not p.stat().st_size: raise RuntimeError("Missing prepared artifact: "+str(p))
        (work/"linux-stage.json").write_text(json.dumps(result,indent=2))
        print("Linux milestone:",result,flush=True)
        return result
    raise RuntimeError("Unexpected completion without Apple build boundary")
if __name__=="__main__" and os.environ.get("SBLADE_REWRITER"):
    instrumented_worker()
elif __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("engine");p.add_argument("source");p.add_argument("work")
    a=p.parse_args();run(a.engine,a.source,a.work)
