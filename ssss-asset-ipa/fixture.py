"""Sparse synthetic data only; no copyrighted game data in this fixture."""
import os
from pathlib import Path
p=Path(os.environ["RUNNER_TEMP"])/"ssss-host/game/original/ssss_seek_fixture.bin"
with p.open("xb") as f:
    for off,val in [(0x80000000,0x31),(0xffffffff,0x42),(0x100000001,0x53),(0x180000000,0x64)]:
        f.seek(off);f.write(bytes([val]))
assert p.stat().st_size==0x180000001
print("SSSS_SPARSE_FILE_FIXTURE_READY",flush=True)
