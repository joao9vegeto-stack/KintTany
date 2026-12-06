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


if __name__ == "__main__":
    unittest.main()
