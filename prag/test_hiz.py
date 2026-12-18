"""Host regression for the generated decision blocks. Pass the batch audit folder."""
from pathlib import Path
import sys
import tempfile
import subprocess

from prag_hiz import FIRST, SECOND, SCANS, queue_source, transform, sha

# Queue source digests in the run 42 build report.
BASE = {FIRST: "28662396b22d7034510fe68e2466bf3d39f6be195ef293937ac558eca3f88ad9",
        SECOND: "73b4c7758a8a00798056e19f64a7bd6c62fefc577e20d4eb923796185d02c640"}

HEADER = """
#include <cmath>
#include <cassert>
using std::isfinite;
using uint = unsigned;
using atomic_uint = uint;
#define device
#define memory_order_relaxed 0
void atomic_fetch_add_explicit(uint* p, uint x, int) { *p += x; }
uint dm_lg_read_abort(uint a) { return a; }
int main() {
    float depths[] = {-0.1f, 0.f, 0.25f, 1.f, 1.1f, NAN, INFINITY, -INFINITY};
    for (float depth : depths) for (uint bits=0; bits<64; ++bits) {
        uint prag_hz[64] = {bits & 1};
        bool pass = bits & 2, seen = bits & 4, more = bits & 8;
        uint dm_lg = (bits & 16) ? 262144u : 127u;
        struct { uint abort; } dm_loop = {bits >> 5};
        bool known = depth == 0.f || depth == 0.25f || depth == 1.f;
        bool promote = !pass && seen && !more && bits < 16 && known;
"""


def test(source):
    code = HEADER
    for key, digest in BASE.items():
        old = dict(source_sha256=digest, original_source_sha256=sha(source/(key+".metal")),
                   reflection_sha256=sha(source/(key+".json")))
        original = queue_source(key, source, old)
        edited = transform(key, original)
        for idx, (site, first, more, passed, z, cmp) in enumerate(SCANS[key]):
            begin = edited.index(f"bool prag_accept_{site} =")
            stop = edited.index(f"if (!_{passed})", begin)
            code += f"""
        {{
            bool _{passed} = pass, prag_seen_{site} = seen, _{more} = more;
            float _{z} = depth;
            {edited[begin:stop]}
            assert(_{passed} == (pass || promote));
            uint expected = {12+3*idx}u + (pass ? 0u : promote ? 1u : 2u);
            for (uint i=1; i<64; ++i) {{
                assert(prag_hz[i] == (i == expected && (bits & 1)));
                prag_hz[i] = 0;
            }}
        }}
"""
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"scans"
        subprocess.run(["c++", "-std=c++17", "-x", "c++", "-", "-o", str(exe)],
                       input=code+"}}\n", text=True, check=True)
        subprocess.run([str(exe)], check=True)
    print("Six generated Hi-Z decisions and counter offsets passed 3072 cases")


if __name__ == "__main__":
    test(Path(sys.argv[1]))
