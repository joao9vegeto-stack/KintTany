import hashlib
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "colab"))
import fast_shader_split as guard


def init(*args):
    pass


def good(job):
    return (job[1], {"key": b"data"}, set(), {})


def unreadable(job):
    return (job[1], {}, set(), ("unreadable", "test", 1))


def die(job):
    os._exit(137)


class GuardTests(unittest.TestCase):
    def test_checkpoint_and_dead_worker(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "rom"
            src.write_bytes(b"fixture")
            guard.CACHE = root / "cache"
            guard.CACHE.mkdir()
            guard.CONTEXT_KEY = "test"
            guard.PREVIOUS_CONTEXT_KEY = guard.LEGACY_CONTEXT_KEY = ""
            guard.SPLIT = types.SimpleNamespace(os=os, scan_file=good)
            job = (str(src), "first")
            pool = guard.IsolatedPool(1, initializer=init, initargs=())
            self.assertEqual(pool.scan(job)[1], {"key": b"data"})
            guard.SPLIT.scan_file = die
            self.assertEqual(pool.scan(job)[1], {"key": b"data"})
            with self.assertRaisesRegex(RuntimeError, "Worker died scanning second"):
                pool.scan((str(src), "second"))
            self.assertEqual(pool.scan(job)[1], {"key": b"data"})
            guard.SPLIT.scan_file = unreadable
            with self.assertRaisesRegex(RuntimeError, "could not scan third"):
                pool.scan((str(src), "third"))

    def test_parallel_checkpoints_in_original_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "rom"
            src.write_bytes(b"fixture")
            guard.CACHE = root / "cache"
            guard.CACHE.mkdir()
            guard.CONTEXT_KEY = "parallel"
            guard.PREVIOUS_CONTEXT_KEY = guard.LEGACY_CONTEXT_KEY = ""
            guard.SPLIT = types.SimpleNamespace(os=os, scan_file=good)
            jobs = [(str(src), str(i)) for i in range(9)]
            with patch.object(guard, "cpu_workers", return_value=2):
                pool = guard.IsolatedPool(2, initializer=init, initargs=())
                self.assertEqual([x[0] for x in pool.scan_many(jobs)], [j[1] for j in jobs])
                guard.SPLIT.scan_file = die
                self.assertEqual([x[0] for x in pool.scan_many(jobs)], [j[1] for j in jobs])

    def test_worker_count_without_linux_procfs(self):
        with patch.object(guard.Path, "read_text", side_effect=FileNotFoundError), \
             patch.object(guard.os, "sysconf", side_effect=ValueError), \
             patch.object(guard.subprocess, "check_output", side_effect=OSError):
            self.assertEqual(guard.cpu_workers(), 1)
            with patch.object(guard, "cpu_workers", side_effect=AssertionError("serial pool needs no probe")):
                self.assertEqual(guard.IsolatedPool(1, initializer=init, initargs=()).workers, 1)

    def test_progress_counts_successes_only(self):
        class P:
            def scan(self, job):
                if job == 2:
                    raise RuntimeError("worker died")
                return job
        from io import StringIO
        from contextlib import redirect_stdout
        out = StringIO()
        with redirect_stdout(out), self.assertRaises(RuntimeError):
            guard.pooled(P(), [1, 2], 2, chunk=16)
        self.assertIn("progress: 1/2", out.getvalue())
        self.assertNotIn("progress: 2/2", out.getvalue())

    def test_unindexed_large_iostore_uses_mmap(self):
        for name in ("pakchunk8-Switch.ucas", "UPPER.UCAS", "data.pak", "data.upak"):
            self.assertTrue(guard.use_mapped_raw(name, 5815695968))
            self.assertFalse(guard.use_mapped_raw(name, 4096))
        self.assertFalse(guard.use_mapped_raw("foo.bin", 5815695968))

    def test_previous_reader_checkpoint_reused(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "rom"
            src.write_bytes(b"fixture")
            guard.CACHE = root / "cache"
            guard.CACHE.mkdir()
            guard.CONTEXT_KEY = "previous"
            guard.PREVIOUS_CONTEXT_KEY = guard.LEGACY_CONTEXT_KEY = ""
            guard.SPLIT = types.SimpleNamespace(os=os, scan_file=good)
            job = (str(src), "completed.ucas")
            pool = guard.IsolatedPool(1, initializer=init, initargs=())
            self.assertEqual(pool.scan(job)[1], {"key": b"data"})
            guard.CONTEXT_KEY = "new"
            guard.PREVIOUS_CONTEXT_KEY = "previous"
            guard.SPLIT.scan_file = die
            self.assertEqual(pool.scan(job)[1], {"key": b"data"})

    def test_romfs_export_lifetime_on_reader_error(self):
        import mmap, re
        if sys.version_info < (3, 12):
            self.skipTest("Python buffer protocol requires 3.12")
        class RomMap:
            def __init__(self, fd):
                self.mapping=mmap.mmap(fd,0,access=mmap.ACCESS_READ)
                self.view=memoryview(self.mapping)[1:]
            def __buffer__(self, flags): return self.view
            def close(self):
                self.view.release()
                self.mapping.close()
        def reader(d):
            offsets=(hit.start() for hit in re.finditer(b"abc",d))
            for h in offsets:
                raise ValueError("real underlying failure")
        with tempfile.TemporaryFile() as f:
            f.write(b"xabcabc"); f.flush()
            mapping=RomMap(f.fileno())
            with self.assertRaisesRegex(RuntimeError,"real underlying failure"):
                guard.run_mapped_reader(reader,mapping,"test.ucas")
            mapping.close()

    def test_romfs_export_lifetime_on_success(self):
        import mmap, re, struct
        if sys.version_info < (3, 12):
            self.skipTest("Python buffer protocol requires 3.12")
        class RomMap:
            def __init__(self, fd):
                self.mapping=mmap.mmap(fd,0,access=mmap.ACCESS_READ)
                self.view=memoryview(self.mapping)[1:]
            def __buffer__(self, flags): return self.view
            def close(self):
                self.view.release()
                self.mapping.close()
        with tempfile.TemporaryFile() as f:
            f.write(b"xabcabc"); f.flush()
            mapping=RomMap(f.fileno())
            self.assertEqual(guard.run_mapped_reader(
                lambda d: [m.start() for m in re.finditer(b"abc",d)],mapping,"test.ucas"),[0,3])
            mapping.close()

    def test_probe_bytes(self):
        class M:
            def __init__(self):
                self.data = b"012BNSH345"
            def __getitem__(self, key):
                return self.data[key]
            def find(self, needle):
                return self.data.find(needle)
        d = guard.Probe(M())
        self.assertIn(b"BNSH", d)
        self.assertNotIn(b"ZZ", d)
        self.assertEqual(d[:3], b"012")

    def test_mapped_buffer_and_64bit_offsets(self):
        import mmap
        import re
        import struct
        if sys.version_info < (3, 12):
            self.skipTest("PEP 688 buffer protocol requires Python 3.12")
        with tempfile.TemporaryFile() as f:
            offset = (1 << 32) + 123
            f.truncate(offset + 16)
            f.seek(offset)
            f.write(b"BNSH\0\0\0\0" + struct.pack("<I", 0x12345678))
            f.flush()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                d = guard.MappedBytes(mm)
                self.assertEqual(d.find(b"BNSH", offset - 1), offset)
                self.assertEqual(struct.unpack_from("<I", d, offset + 8)[0], 0x12345678)
                self.assertEqual(re.compile(b"BNSH").search(d, offset - 1).start(), offset)
                self.assertEqual(d[offset:offset + 8], b"BNSH\0\0\0\0")
                with self.assertRaisesRegex(RuntimeError, "giant allocation"):
                    d[:1 << 30]

    def test_mapped_matches_bytes_on_small_fixture(self):
        import mmap
        import re
        if sys.version_info < (3, 12):
            self.skipTest("PEP 688 buffer protocol requires Python 3.12")
        raw = b"first BNSH\0\0\0\0 x BAHS second BNSH\0\0\0\0"
        with tempfile.TemporaryFile() as f:
            f.write(raw)
            f.flush()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                d = guard.MappedBytes(mm)
                self.assertEqual([m.start() for m in re.finditer(b"BNSH", d)],
                                 [m.start() for m in re.finditer(b"BNSH", raw)])
                self.assertEqual(b"BAHS" in d, b"BAHS" in raw)
                self.assertEqual(d.find(b"second"), raw.find(b"second"))
                self.assertTrue(d.startswith(b"first"))
                self.assertTrue(d.endswith(b"\0\0\0\0"))


if __name__ == "__main__":
    unittest.main()
