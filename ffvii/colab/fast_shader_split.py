"""FF2iOS: native CRILAYLA and bounded checkpointed parallel shader scan."""
import ctypes
import struct
import subprocess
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
LEGACY_CONTEXT_KEY = ""
PREVIOUS_CONTEXT_KEY = ""
REAL_POOL = futures.ProcessPoolExecutor
LARGE = 128 << 20


LIB=None
REFERENCE=None
CHECKED=0



def native_decode(data):
    if len(data)<272 or data[:8]!=b"CRILAYLA":
        raise ValueError("not CRILAYLA")
    us,cs=struct.unpack_from("<II",data,8)
    if cs>len(data)-272:
        raise ValueError("CRILAYLA truncated input")
    # A valid stream emits at most 270+ bytes per 8-bit continuation.
    # This generous bound prevents a corrupt length from requesting GiBs.
    if us>cs*300+256:
        raise ValueError("CRILAYLA impossible expansion")
    out=ctypes.create_string_buffer(us+256)
    rc=LIB(data,len(data),out,len(out))
    if rc:
        raise ValueError(f"CRILAYLA native rejected corrupt stream ({rc})")
    return out.raw

def checked_decode(data):
    global CHECKED
    result=native_decode(data)
    # Compare actual game samples with the original reference implementation
    # in every worker, not just a synthetic stream.
    if CHECKED<3 and len(result)<=2*1024*1024:
        if result!=REFERENCE(data):
            raise RuntimeError("CRILAYLA native/reference mismatch; refusing shader split")
        CHECKED+=1
        if CHECKED==3:
            print(f"[FF2iOS] CRILAYLA worker {os.getpid()}: 3 real entries byte-identical to NXNative Python",flush=True)
    return result

def fixture(bits,n):
    bits+="0"*(-len(bits)%8)
    payload=bytes(int(bits[i:i+8],2) for i in range(0,len(bits),8))[::-1]
    return b"CRILAYLA"+struct.pack("<II",n,len(payload))+payload+b"H"*256

def verify_decoder():
    import random
    rng=random.Random(42)
    for n in (0,1,3,256,8192):
        raw=rng.randbytes(n)
        data=fixture("".join("0"+f"{v:08b}" for v in raw[::-1]),n)
        if native_decode(data)!=REFERENCE(data) or native_decode(data)!=b"H"*256+raw:
            raise RuntimeError("CRILAYLA literal test failed")
    for raw,bits,n in (
        (b"ABC"*5,"".join("0"+f"{v:08b}" for v in b"CBA")+"1"+"0"*13+"11"+"110",15),
        (b"DEFABCDEF","".join("0"+f"{v:08b}" for v in b"FEDCBA")+"1"+f"{3:013b}"+"00",9),
        (b"A"*303,"".join("0"+f"{v:08b}" for v in b"AAA")+"1"+"0"*13+"11"+"111"+"11111"+"11111111"+"00000001",303),
    ):
        data=fixture(bits,n)
        if native_decode(data)!=REFERENCE(data) or native_decode(data)!=b"H"*256+raw:
            raise RuntimeError("CRILAYLA match test failed")
    try: native_decode(fixture("1"+"0"*13+"00",3))
    except ValueError: pass
    else: raise RuntimeError("CRILAYLA invalid backreference accepted")

def install():
    global LIB,REFERENCE,CHECKED
    import cpk
    if REFERENCE is None:
        REFERENCE=cpk.crilayla
    path=os.environ["FFVII_CRILAYLA_LIB"]
    lib=ctypes.CDLL(path)
    fn=lib.winx_crilayla
    fn.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t]
    fn.restype=ctypes.c_int
    LIB=fn
    CHECKED=0
    cpk.crilayla=checked_decode

def cpu_workers():
    # Linux is the real scanner host; the regression suite also runs on macOS.
    count = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 2)
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()
        if quota != "max":
            count = min(count, max(1, (int(quota) + int(period) - 1) // int(period)))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    limits = []
    try:
        limits.append(int(Path("/sys/fs/cgroup/memory.max").read_text()))
    except (OSError, ValueError):
        pass
    try:
        limits.append(int(next(l.split()[1] for l in Path("/proc/meminfo").read_text().splitlines()
                               if l.startswith("MemTotal:"))) * 1024)
    except (OSError, ValueError, StopIteration):
        pass
    if not limits:
        try:
            limits.append(int(os.sysconf("SC_PHYS_PAGES")) * int(os.sysconf("SC_PAGE_SIZE")))
        except (OSError, ValueError, AttributeError):
            pass
    if not limits and sys.platform == "darwin":
        try:
            limits.append(int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True)))
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    mem = min((n for n in limits if n > 0), default=0)
    return max(1, min(count, 4, max(1, (mem - 2*1024**3) // (3*1024**3))))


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


def cache_key(job, initargs, context=None):
    st = SPLIT.os.stat(job[0])
    return hashlib.sha256(pickle.dumps((CONTEXT_KEY if context is None else context, job, st.st_size,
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
        self.workers = 1 if int(workers) <= 1 else max(1, min(int(workers), cpu_workers()))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cached(self, job):
        key = cache_key(job, self.initargs)
        path = CACHE / (key + ".pickle")
        result = load_result(path)
        for context in (PREVIOUS_CONTEXT_KEY, LEGACY_CONTEXT_KEY):
            if result is None and context:
                old = CACHE / (cache_key(job, self.initargs, context) + ".pickle")
                result = load_result(old)
        if result is not None and result[0] == job[1]:
            print(f"[FF2iOS] checkpoint reused: {job[1]} ({len(result[1])} shaders)", flush=True)
            return path, result
        return path, None

    def scan(self, job):
        path, result = self.cached(job)
        if result is not None:
            return result
        size = SPLIT.os.stat(job[0]).st_size
        print(f"[FF2iOS] scanning {job[1]} | source {size / 2**20:.1f} MiB | J=1", flush=True)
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
                        print(f"[FF2iOS] active {job[1]} | {time.monotonic()-started:.0f}s | {memory_state()}", flush=True)
        except (BrokenProcessPool, MemoryError) as exc:
            print(f"[FF2iOS] FAILED FILE: {job[1]} | {size} bytes\nbefore={before}\nafter={memory_state()}", flush=True)
            raise RuntimeError(f"Worker died scanning {job[1]}; completed checkpoints retained. "
                               "Compare memory.events (oom_kill) above; if a single file exceeds RAM, use high-RAM or a format-specific reader.") from exc
        result = load_result(path)
        if result is None or result[0] != job[1]:
            raise RuntimeError(f"Missing or invalid shader checkpoint: {job[1]}")
        print(f"[FF2iOS] verified {job[1]}: {len(result[1])} shaders | {time.monotonic()-started:.1f}s", flush=True)
        return result


    def scan_many(self, jobs):
        """Preserve job order, bounded in-flight tasks; recycle workers each batch."""
        jobs = list(jobs)
        if self.workers == 1:
            for job in jobs:
                yield self.scan(job)
            return
        # Keep batches small: release accumulated native/Python buffers regularly.
        # Parallelize the CPK ranges and small files, isolate large raw files.
        start = 0
        while start < len(jobs):
            batch = jobs[start:start + self.workers * 4]
            start += len(batch)
            results = [None] * len(batch)
            pending = []
            for i, job in enumerate(batch):
                path, result = self.cached(job)
                if result is not None:
                    results[i] = result
                elif len(job) == 2 and SPLIT.os.stat(job[0]).st_size >= LARGE:
                    results[i] = self.scan(job)
                else:
                    pending.append((i, job, path))
            if pending:
                try:
                    with REAL_POOL(max_workers=self.workers, mp_context=mp.get_context("fork"),
                                   initializer=self.initializer, initargs=self.initargs) as pool:
                        tasks = {pool.submit(write_result, job, path):(i, job, path)
                                 for i, job, path in pending}
                        while tasks:
                            done, _ = futures.wait(tasks, timeout=30, return_when=futures.FIRST_COMPLETED)
                            if not done:
                                print(f"[FF2iOS] Active batch: {len(tasks)} pending | {memory_state()}", flush=True)
                            for task in done:
                                i, job, path = tasks.pop(task)
                                task.result()
                                result = load_result(path)
                                if result is None or result[0] != job[1]:
                                    raise RuntimeError(f"Invalid shader checkpoint: {job[1]}")
                                results[i] = result
                                print(f"[FF2iOS] Verified {job[1]}: {len(result[1])} shaders", flush=True)
                except (BrokenProcessPool, MemoryError):
                    # Reuse successful writes; isolate remaining jobs and lower RAM pressure.
                    self.workers = 1
                    print("[FF2iOS] Parallel worker failed; reverting to isolated scans, preserving checkpoints.", flush=True)
                    for i, job, path in pending:
                        if results[i] is None:
                            results[i] = self.scan(job)
            yield from results

    def map(self, fn, jobs):
        if fn is not SPLIT.scan_file:
            raise RuntimeError("Unexpected upstream shader executor map function")
        yield from self.scan_many(jobs)


def pooled(ex, jobs, total, start=0, chunk=1):
    results = []
    scans = ex.scan_many(jobs) if hasattr(ex, 'scan_many') else (ex.scan(job) for job in jobs)
    for i, result in enumerate(scans, start + 1):
        results.append(result)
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



class MappedBytes(Probe):
    """Read-only buffer for the existing shader readers, never a whole-file bytes copy."""
    def __len__(self):
        return len(self.mapping)

    def __buffer__(self, flags):
        # romfs._Map already owns a bounded view. Export an independent
        # slice, not another Python-level export of its persistent view.
        view = getattr(self.mapping, "view", None)
        return view[:] if view is not None else memoryview(self.mapping)

    def __release_buffer__(self, view):
        view.release()

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(len(self))
            n = len(range(start, stop, step))
            if n > 128 << 20:
                raise RuntimeError(f"Unverified shader candidate requests {n} bytes at {start:#x}; refusing giant allocation")
        return self.mapping[key]

    def find(self, needle, start=0, end=None):
        return self.mapping.find(needle, start, len(self) if end is None else end)

    def rfind(self, needle, start=0, end=None):
        return self.mapping.rfind(needle, start, len(self) if end is None else end)

    def startswith(self, prefix, start=0, end=None):
        if isinstance(prefix, tuple):
            return any(self.startswith(p, start, end) for p in prefix)
        a, b, _ = slice(start, end).indices(len(self))
        return a + len(prefix) <= b and self[a:a + len(prefix)] == prefix

    def endswith(self, suffix, start=0, end=None):
        if isinstance(suffix, tuple):
            return any(self.endswith(p, start, end) for p in suffix)
        a, b, _ = slice(start, end).indices(len(self))
        return b - len(suffix) >= a and self[b - len(suffix):b] == suffix


def run_mapped_reader(reader, mapping, rel):
    """Release exception-owned regex generators before the mmap is closed."""
    import gc
    import traceback
    failure = None
    try:
        return reader(MappedBytes(mapping))
    except (Exception, SystemExit) as exc:
        failure = f"{type(exc).__name__}: {exc}"
        print(f"[FF2iOS] ORIGINAL MAPPED SCAN ERROR {rel}: {failure}", flush=True)
        traceback.print_exception(exc)
        traceback.clear_frames(exc.__traceback__)
        # A suspended regex generator in a failing reader retains a Py_buffer.
        # Clear the traceback and collect before closing the RomFS mapping.
    gc.collect()
    raise RuntimeError(f"{rel}: mapped reader failed: {failure}") from None


def mapped_raw_scan(path, rel, head, found, trees):
    """Run the exact original raw-reader tail over the full mapped archive.

    Offsets are absolute, even over 4 GiB. The buffer protocol allows struct
    and re to read directly; only validated sections are copied. No archive member decompression is claimed:
    this preserves upstream raw scan scope for UPAK/UCAS/PAK.
    """
    from romfs import mmap
    import unityfs
    with SPLIT.open(path, "rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            def reader(d):
                if (head[:4] in (SPLIT.ZSTD_MAGIC, b"Yaz0")
                        or head[:3] == b"\x1f\x8b\x08"
                        or (head[4:5] == b"\x78" and path.endswith(".gz"))
                        or head[4:8] in (SPLIT.ZSTD_MAGIC, SPLIT.LZ4_FRAME_MAGIC)
                        or head[:3] == b"XNB" or head[:8] == b"UnityFS\0"
                        or (head[8:11] == b"\0\0\0" and unityfs.is_serialized(d))):
                    raise RuntimeError(f"{rel}: mapped raw reader cannot decode a top-level compressed container")
                print(f"[FF2iOS] full mapped shader scan: {rel} | {len(d):,} bytes | no whole-file allocation", flush=True)
                return SPLIT._d2de_mapped_tail(path, rel, head, found, trees, d)
            result = run_mapped_reader(reader, mapping, rel)
            print(f"[FF2iOS] mapped scan completed: {rel} | {len(result[1])} shaders", flush=True)
            return result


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
        print(f"[FF2iOS] full mmap prefilter (no matching shader markers): {path}", flush=True)
    return empty


def use_mapped_raw(path, size):
    # Unreal IoStore data and raw PAKs can be larger than all available RAM.
    # Indexed jobs have already returned above the raw fallback; preserve
    # the original scan of unindexed containers, including absolute offsets.
    return size >= LARGE and str(path).lower().endswith((".upak", ".ucas", ".pak"))


def install_glslc_bounds(module):
    """Move the upstream fallback range checks ahead of the bytes copies."""
    src = inspect.getsource(module.glslc_shaders)
    old = ("        ctl, code = d[c:c + nctl], d[c + nctl:c + nctl + ncode]\n"
           "        st = glslc_stage(ctl, code) if nctl >= 0x760 and not nctl & 3 and c + nctl + ncode <= h + size else None")
    new = ("        if nctl < 0x760 or nctl & 3 or c + nctl + ncode > h + size: continue\n"
           "        ctl, code = d[c:c + nctl], d[c + nctl:c + nctl + ncode]\n"
           "        st = glslc_stage(ctl, code)")
    if src.count(old) != 1:
        raise RuntimeError("Pinned GLSLC fallback differs; refusing unsafe transform")
    exec(compile(src.replace(old, new, 1), module.glslc_shaders.__code__.co_filename, "exec"), module.__dict__)


def install_prefilter(module):
    install_glslc_bounds(module)
    src = inspect.getsource(module.scan_file_in)
    anchor = "    else:\n        with open(path, 'rb') as f: d = f.read()\n    if d[:4] == b'SHN!'"
    tail_anchor = "    if d[:4] == b'SHN!'"
    if src.count(anchor) != 1 or src.count(tail_anchor) != 1 or "elif " + NEGATIVE + ": return rel, {}, set(), {}" not in src:
        raise RuntimeError("Pinned shader scanner differs; refusing unverified mapped transform")
    # Extract the original post-read code verbatim: all format dispatch,
    # shader checks, offsets, pairs and keys are exactly upstream's.
    tail = src[src.index(tail_anchor):]
    module.__dict__["_d2de_raw_no_shader"] = raw_no_shader
    module.__dict__["_ffvii_use_mapped_raw"] = use_mapped_raw
    module.__dict__["_d2de_mapped_raw_scan"] = mapped_raw_scan
    exec(compile("def _d2de_mapped_tail(path, rel, head, found, trees, d):\n" + tail,
                 module.scan_file_in.__code__.co_filename, "exec"), module.__dict__)
    replacement = ("    else:\n"
                   "        if _ffvii_use_mapped_raw(path, os.path.getsize(path)):\n"
                   "            return _d2de_mapped_raw_scan(path, rel, head, found, trees)\n"
                   "        if _d2de_raw_no_shader(path, head): return rel, {}, set(), {}\n"
                   "        with open(path, 'rb') as f: d = f.read()\n    if d[:4] == b'SHN!'")
    exec(compile(src.replace(anchor, replacement), module.scan_file_in.__code__.co_filename, "exec"), module.__dict__)

def context_key(original, args, wrapper_bytes=None):
    engine = original.parents[3]
    h = hashlib.sha256(Path(__file__).read_bytes() if wrapper_bytes is None else wrapper_bytes)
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
    global SPLIT, CACHE, CONTEXT_KEY, LEGACY_CONTEXT_KEY, PREVIOUS_CONTEXT_KEY
    import faulthandler
    faulthandler.enable(all_threads=True)
    original = Path(sys.argv.pop(1)).resolve()
    engine = original.parents[3]
    for p in (original.parent, engine / "dm/tools", engine / "dm/games"):
        sys.path.insert(0, str(p))
    import shader_split
    SPLIT = shader_split
    CONTEXT_KEY = context_key(original, sys.argv[1:])
    # Preserve verified per-file checkpoints from the exact previous reader.
    # Recompute the OLD context using its actual bytes plus current engine,
    # profile, inputs, metadata and environment; never accept a foreign cache.
    previous = Path(__file__).with_name("cache_compat") / "fast_shader_split.v1"
    if not previous.is_file():
        raise RuntimeError("Previous shader reader fingerprint source missing")
    LEGACY_CONTEXT_KEY = context_key(original, sys.argv[1:], previous.read_bytes())
    previous_v2 = previous.with_name("fast_shader_split.v2")
    if not previous_v2.is_file():
        raise RuntimeError("Second shader reader fingerprint source missing")
    PREVIOUS_CONTEXT_KEY = context_key(original, sys.argv[1:], previous_v2.read_bytes())
    source = Path(__file__).with_name("crilayla.c")
    digest = hashlib.sha256(source.read_bytes()).hexdigest()[:16]
    cache = Path("/content/ffvii/native-tools/crilayla") / digest
    cache.mkdir(parents=True, exist_ok=True)
    library = cache / "crilayla.so"
    if not library.is_file():
        temp = library.with_suffix(".part")
        subprocess.run(["gcc", "-O3", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        str(source), "-o", str(temp)], check=True)
        temp.replace(library)
    os.environ["FFVII_CRILAYLA_LIB"] = str(library)
    install()
    verify_decoder()
    # pkg.partial/pkg is discarded by the builder after each attempt, so
    # place durable per-file checkpoints beside it, not inside it.
    CACHE = Path(sys.argv[3]).parent.parent / "scan-checkpoints-v1"
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    install_prefilter(shader_split)
    shader_split.cf = types.SimpleNamespace(ProcessPoolExecutor=IsolatedPool)
    shader_split.pooled = pooled
    jobs = cpu_workers()
    os.environ["J"] = str(jobs)
    shader_split.J = jobs
    print(f"[FF2iOS] native CRILAYLA verified; J={jobs}; bounded parallel scan; original shader readers; checkpoint={CACHE}; memory={memory_state()}", flush=True)
    shader_split.main()
    print("[FF2iOS] full upstream shader package completed", flush=True)


if __name__ == "__main__":
    main()
