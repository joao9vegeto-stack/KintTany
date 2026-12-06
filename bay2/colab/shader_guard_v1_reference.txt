"""D2DE2iOS: original NXNative scan, one isolated Linux worker per file/range.
No native CRILAYLA override. Only scheduling, cache and an equivalent raw prefilter
are changed; upstream still generates the shader package and tables.
"""
import concurrent.futures as futures
import contextlib
import hashlib
import inspect
import json
import multiprocessing as mp
import os
from pathlib import Path
import pickle
import sys
import time
import types
from concurrent.futures.process import BrokenProcessPool

SPLIT = None
CACHE = None
CONTEXT_KEY = ""
REAL_POOL = futures.ProcessPoolExecutor
LARGE = 128 << 20


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(4 << 20), b""):
            h.update(block)
    return h.hexdigest()


def memory_state():
    out = {}
    for name in ("memory.current", "memory.max", "memory.peak", "memory.events"):
        try:
            out[name] = (Path("/sys/fs/cgroup") / name).read_text().strip().replace("\n", "; ")
        except OSError:
            pass
    try:
        out["MemAvailable"] = next(line for line in Path("/proc/meminfo").read_text().splitlines()
                                   if line.startswith("MemAvailable:"))
    except (OSError, StopIteration):
        pass
    return out


def cache_key(job, initargs):
    st = SPLIT.os.stat(job[0])
    return hashlib.sha256(pickle.dumps((CONTEXT_KEY, job, st.st_size,
                                       st.st_mtime_ns, initargs), protocol=5)).hexdigest()


def load_result(path):
    marker = path.with_suffix(".sha256")
    try:
        if path.is_symlink() or marker.is_symlink() or not marker.is_file():
            return None
        if marker.read_text().strip() != sha_file(path):
            return None
        with path.open("rb") as stream:
            result = pickle.load(stream)
        if not isinstance(result, tuple) or len(result) != 4 or isinstance(result[3], tuple):
            return None
        return result
    except (OSError, ValueError, EOFError, pickle.UnpicklingError, TypeError):
        return None


def write_result(job, path):
    result = SPLIT.scan_file(job)
    if isinstance(result[3], tuple):
        raise RuntimeError(f"NXNative could not scan {job[1]}: {result[3]}")
    tmp = path.with_suffix(".partial")
    marker = path.with_suffix(".sha256")
    mt = marker.with_suffix(".tmp")
    with tmp.open("wb") as stream:
        pickle.dump(result, stream, protocol=5)
        stream.flush()
        os.fsync(stream.fileno())
    mt.write_text(sha_file(tmp) + "\n")
    tmp.replace(path)
    mt.replace(marker)
    return len(result[1])


class IsolatedPool:
    """Compatible with the two uses of ProcessPoolExecutor in upstream main."""
    def __init__(self, workers, *, initializer, initargs):
        self.initializer, self.initargs = initializer, initargs

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def scan(self, job):
        key = cache_key(job, self.initargs)
        path = CACHE / (key + ".pickle")
        result = load_result(path)
        if result is not None and result[0] == job[1]:
            print(f"[D2DE2iOS] checkpoint reused: {job[1]} ({len(result[1])} shaders)", flush=True)
            return result
        size = SPLIT.os.stat(job[0]).st_size
        print(f"[D2DE2iOS] scanning {job[1]} | source {size / 2**20:.1f} MiB | J=1", flush=True)
        before = memory_state()
        started = time.monotonic()
        try:
            # Linux fork preserves the original virtual RomFS environment and
            # original module globals; one fresh child per file releases RAM.
            with REAL_POOL(max_workers=1, mp_context=mp.get_context("fork"),
                           initializer=self.initializer, initargs=self.initargs) as pool:
                task = pool.submit(write_result, job, path)
                while True:
                    try:
                        task.result(timeout=30)
                        break
                    except futures.TimeoutError:
                        if task.done():
                            raise
                        print(f"[D2DE2iOS] active {job[1]} | {time.monotonic()-started:.0f}s | {memory_state()}", flush=True)
        except (BrokenProcessPool, MemoryError) as exc:
            print(f"[D2DE2iOS] FAILED FILE: {job[1]} | {size} bytes\nbefore={before}\nafter={memory_state()}", flush=True)
            raise RuntimeError(f"Worker died scanning {job[1]}; completed checkpoints retained. "
                               "Compare memory.events (oom_kill) above; if a single file exceeds RAM, use high-RAM or a format-specific reader.") from exc
        result = load_result(path)
        if result is None or result[0] != job[1]:
            raise RuntimeError(f"Missing or invalid shader checkpoint: {job[1]}")
        print(f"[D2DE2iOS] verified {job[1]}: {len(result[1])} shaders | {time.monotonic()-started:.1f}s", flush=True)
        return result

    def map(self, fn, jobs):
        if fn is not SPLIT.scan_file:
            raise RuntimeError("Unexpected upstream shader executor map function")
        for job in jobs:
            yield self.scan(job)


def pooled(ex, jobs, total, start=0, chunk=1):
    results = []
    for i, job in enumerate(jobs, start + 1):
        results.append(ex.scan(job))
        print(f"progress: {i}/{total}", flush=True)
    return results


class Probe:
    """Use find for byte-substring tests on either real or virtual RomFS mmap."""
    def __init__(self, mapping):
        self.mapping = mapping

    def __getitem__(self, key):
        return self.mapping[key]

    def __contains__(self, needle):
        return self.mapping.find(needle) >= 0


# Exact upstream negative prefilter at the pinned engine revision.
NEGATIVE = r"""b'BNSH\0\0\0\0' not in d and b'BAHS' not in d and d[:4] != b'MSHD' and d[:4] != b'NDSR' and d[:4] != b'NARC' and d[:4] != b'NDVE' and not (d[:4] == b'SARC' and b'Yaz0' in d) and b'\x91\x68\x86\x19' not in d and MGFX not in d and NEEDLE not in d and d[:8] != PACX4 and d[:8] != SUMO_MUX and SUMO_NX not in d and NVNSH not in d"""


def raw_no_shader(path, head):
    # Only the exact raw-read fallback calls this. All special readers above
    # it are untouched; compressed/ambiguous files always use the original.
    if SPLIT.os.stat(path).st_size < LARGE:
        return False
    if (head[:4] in (SPLIT.ZSTD_MAGIC, b"SHN!", b"Yaz0")
            or head[:8] == SPLIT.CIVBSF
            or head[:3] == b"\x1f\x8b\x08"
            or (head[4:5] == b"\x78" and path.endswith(".gz"))
            or head[:4] in (b"HCPS", b"xbc1", b"DRSM", b"RYHP")
            or head[:8] == b"cmp\0zlib" or head[8:12] == SPLIT.GFX_MAGIC
            or head[4:8] in (SPLIT.ZSTD_MAGIC, SPLIT.LZ4_FRAME_MAGIC)
            or head[:3] == b"XNB" or head[:8] == b"UnityFS\0"):
        return False
    from romfs import mmap
    import unityfs
    with SPLIT.open(path, "rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            if head[8:11] == b"\0\0\0" and unityfs.is_serialized(mapping):
                return False
            d = Probe(mapping)
            # Identical expression to the verified upstream prefilter. It
            # scans the full mapped bytes; no filename/size-based omission.
            empty = eval(NEGATIVE, SPLIT.__dict__, {"d": d})
    if empty:
        print(f"[D2DE2iOS] full mmap prefilter (no matching shader markers): {path}", flush=True)
    return empty


def install_prefilter(module):
    src = inspect.getsource(module.scan_file_in)
    anchor = "    else:\n        with open(path, 'rb') as f: d = f.read()\n    if d[:4] == b'SHN!'"
    if src.count(anchor) != 1 or "elif " + NEGATIVE + ": return rel, {}, set(), {}" not in src:
        raise RuntimeError("Pinned shader scanner differs; refusing unverified prefilter transform")
    replacement = ("    else:\n        if _d2de_raw_no_shader(path, head): return rel, {}, set(), {}\n"
                   "        with open(path, 'rb') as f: d = f.read()\n    if d[:4] == b'SHN!'")
    module.__dict__["_d2de_raw_no_shader"] = raw_no_shader
    exec(compile(src.replace(anchor, replacement), module.scan_file_in.__code__.co_filename, "exec"), module.__dict__)


def context_key(original, args):
    engine = original.parents[3]
    h = hashlib.sha256(Path(__file__).read_bytes())
    for folder in (original.parent, engine / "dm/tools", engine / "dm/games"):
        for p in sorted(folder.glob("*.py")):
            h.update(str(p.relative_to(engine)).encode())
            h.update(bytes.fromhex(sha_file(p)))
    # Profile groups/key rules affect shader extraction.
    h.update((SPLIT.GAME.dir / "game.tsv").read_bytes())
    for p in (args[0] + "," + args[1] + ("," + args[7] if len(args) > 7 else "")).split(","):
        if not p:
            continue
        st = SPLIT.os.stat(p)
        h.update(repr((p, st.st_size, st.st_mtime_ns)).encode())
    h.update(repr(sorted((k, v) for k, v in os.environ.items() if k.startswith("DM_"))).encode())
    return h.hexdigest()


def main():
    global SPLIT, CACHE, CONTEXT_KEY
    import faulthandler
    faulthandler.enable(all_threads=True)
    original = Path(sys.argv.pop(1)).resolve()
    engine = original.parents[3]
    for p in (original.parent, engine / "dm/tools", engine / "dm/games"):
        sys.path.insert(0, str(p))
    import shader_split
    SPLIT = shader_split
    CONTEXT_KEY = context_key(original, sys.argv[1:])
    # pkg.partial/pkg is discarded by the builder after each attempt, so
    # place durable per-file checkpoints beside it, not inside it.
    CACHE = Path(sys.argv[3]).parent.parent / "scan-checkpoints-v1"
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    install_prefilter(shader_split)
    shader_split.cf = types.SimpleNamespace(ProcessPoolExecutor=IsolatedPool)
    shader_split.pooled = pooled
    os.environ["J"] = "1"
    print(f"[D2DE2iOS] serial isolated shader scan; original decoders; checkpoint={CACHE}; memory={memory_state()}", flush=True)
    shader_split.main()
    print("[D2DE2iOS] full upstream shader package completed", flush=True)


if __name__ == "__main__":
    main()
