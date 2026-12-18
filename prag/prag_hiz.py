"""Conservative hierarchical depth for the two persistent visibility queues."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess

import run9_shader
from shader_audit import TARGETS, persistent_transform, replace_once, sha

FIRST = "251426e9d44fd558"
SECOND = run9_shader.KEY
CHAIN = "7752ec7001b4"
# Outer loop site, first local, loop continuation, any depth pass, nearest z,
# comparison. A zero returned by these blocks suppresses the whole candidate.
# Keep the game's own positive class (1 or 2), including the refinement test.
SCANS = {
    FIRST: ((8, 6193, 6191, 6265, 5481, 6263),
            (10, 6393, 6391, 6469, 5481, 6467)),
    SECOND: ((3, 1747, 1745, 1819, 1373, 1817),
             (5, 1947, 1945, 2019, 1373, 2017),
             (14, 8889, 8887, 8961, 8559, 8959),
             (16, 9091, 9089, 9167, 8559, 9165)),
}
MASK = "dm_mwa_ballot(true, gl_SubgroupInvocationID).x"
ACTIVE = "uint((ulong)simd_active_threads_mask())"
MASKS = {FIRST: (60, (6621, 6633)), SECOND: (75, (2119, 2129, 9269, 9283))}
PROBE = "device uint* prag_hz [[buffer(12)]]"


def require(ok, msg):
    if not ok:
        raise RuntimeError("Prag visibility: " + msg)


def queue_source(key, source, previous):
    # Verify that all existing queue fixes were carried forward byte for byte.
    raw = source / (key + ".metal")
    ref = source / (key + ".json")
    hashes = TARGETS[key][:2] if key == FIRST else (run9_shader.SOURCE, run9_shader.REF)
    require((sha(raw), sha(ref)) == hashes, key + " source identity")
    require((previous["original_source_sha256"], previous["reflection_sha256"]) == hashes,
            key + " base IPA metadata")
    r = json.loads(ref.read_text())
    require((r["key"], r["stage"], r["chain"], r["entry"], r["threadgroup_size"], r["drv_reads"])
            == (key + "_b", "cs", CHAIN, "main0", [32, 1, 1], {}), key + " ABI")
    s = raw.read_text()
    s = persistent_transform(key, s) if key == FIRST else run9_shader.transform(s)
    require(hashlib.sha256(s.encode()).hexdigest() == previous["source_sha256"], key + " queue")
    require(s.count("dm_loop_site ") == len(r["loop_sites"]), key + " loop layout")
    return s


def scan(s, index, spec):
    site, first, more, passed, z, cmp_id = spec
    start = re.search(r"^( +)do\n\1\{\n\1    (?:float|int) _" + str(first) + r" = ", s, re.M)
    require(start, "start of scan " + str(site))
    indent = start[1]
    end = f"}} while ((_{more}) && dm_lg_go(dm_lg, dm_loop, {site}u) /* dm_loop_site {site}: main0 */);"
    guard = end + "\n" + indent + f"if (!_{passed})"
    require(s.count(guard) == 1, "end of scan " + str(site))
    body = s[start.start():s.index(guard)]
    test = f"bool _{cmp_id} = _{cmp_id-8} >= _{cmp_id-2};"
    require(body.count("cp_t_cb65538_3040405A.sample(") == 2 and test in body and
            f"_{passed} = _{cmp_id};" in body and f"? 0.0 : _{z};" in body, "depth test")
    # Promote only after the original scan has exhausted the rectangle, never
    # on the first failed texel. Keep empty, aborted and invalid scans unchanged.
    seen = f"prag_seen_{site}"
    s = s[:start.start()] + indent + f"bool {seen} = false;\n" + s[start.start():]
    s = replace_once(s, test, f"{seen} = true; " + test)
    lines = [
        f"bool prag_accept_{site} = false;",
        f"if (!_{passed} && {seen} && !_{more} && dm_lg < 262144u &&",
        f"    isfinite(_{z}) && _{z} >= 0.0f && _{z} <= 1.0f)",
        f"    prag_accept_{site} = dm_lg_read_abort(dm_loop.abort) == 0u;",
        "if (prag_hz[0]) {",
        f"    uint bin = _{passed} ? 0u : (prag_accept_{site} ? 1u : 2u);",
        f"    atomic_fetch_add_explicit((device atomic_uint*)(prag_hz + {12+3*index}u + bin), 1u, memory_order_relaxed);",
        "}",
        f"_{passed} = _{passed} || prag_accept_{site};",
        f"if (!_{passed})",
    ]
    return replace_once(s, guard, end + "\n" + "\n".join(indent + line for line in lines))


def transform(key, s):
    baseline = s
    require("[[buffer(12)]]" not in s and "prag_hz" not in s, key + " probe conflict")
    s = replace_once(s, "kernel void main0(", "kernel void main0(" + PROBE + ", ")
    require(s.count("cp_t_cb65538_3040405A.sample(") == 2 * len(SCANS[key]), key + " samples")
    for i, spec in enumerate(SCANS[key]):
        s = scan(s, i, spec)
    # Only the literal-true votes are masks of the lanes executing this block.
    # Avoid relying on speculative ballot(true) across divergent queue branches.
    # Leave predicate ballots unchanged. Compare selected allocation sites at
    # runtime, with neither the comparison nor the probe driving the output.
    n, monitor = MASKS[key]
    require(s.count(MASK) == n, key + " ballot layout")
    s = s.replace(MASK, ACTIVE)
    for ident in monitor:
        line = f"uint _{ident} = {ACTIVE};"
        s = replace_once(s, line, line + f"""
        uint prag_vote_{ident} = {MASK};
        if (prag_hz[0] && gl_SubgroupInvocationID == ctz(_{ident})) {{
            uint diff = uint(prag_vote_{ident} != _{ident});
            atomic_fetch_add_explicit((device atomic_uint*)(prag_hz + 24u + diff), 1u, memory_order_relaxed);
        }}""")
    require(s.count(MASK) == len(monitor), key + " vote probes")
    for token in ("dm_loop_site ", "dm_lg_go(", "dm_prag_queue_poll(", "atomic_thread_fence(",
                  "atomic_compare_exchange_weak_explicit(", "cp_t_cb65538_3040405A.sample("):
        require(s.count(token) == baseline.count(token), key + " changed " + token)
    return s


def compile_queues(source: Path, work: Path, app: Path, overrides: dict):
    # Run 43 changed the six scans without fixing the holes. Restore the
    # original decisions and work from the verified pre-experiment sources.
    import prag_emit, direct_vis, instance_clip
    out = {}
    for key, sites in prag_emit.SITES.items():
        rel = f"msl/b-{CHAIN}/{key}_b.metallib"
        old = overrides[rel]
        dest = app / rel
        require(sha(dest) == old["sha256"], key + " original override")
        s = direct_vis.transform(key, prag_emit.transform(key, queue_source(key, source, old)))
        s = instance_clip.clusters(key,s)
        msl = work / (key + "_b.metal")
        air = work / (key + "_b.air")
        lib = work / (key + "_b.metallib")
        msl.write_text(s)
        tool = ["xcrun", "-sdk", "iphoneos"]
        subprocess.run(tool + ["metal", "-std=metal4.0", "-c", "-O1", "-mios-version-min=26.0",
                               "-fmetal-math-mode=safe", "-fpreserve-invariance", "-fwrapv",
                               str(msl), "-o", str(air)], check=True)
        subprocess.run(tool + ["metallib", str(air), "-o", str(lib)], check=True)
        require(lib.read_bytes()[:4] == b"MTLB" and sha(lib) != old["sha256"], key + " output")
        lib.replace(dest)
        out[rel] = dict(sha256=sha(dest), size=dest.stat().st_size, source_sha256=sha(msl),
                         original_source_sha256=old["original_source_sha256"],
                         reflection_sha256=old["reflection_sha256"], reflection_unchanged=False,
                         probe_buffer=12, queue_source_sha256=old["source_sha256"],
                         scalar_reservations=len(sites), section_stride=32,
                         direct_instances=True, homogeneous_cluster_clip=(key==FIRST), global_job_ring=False, retest_tickets=(key==SECOND),
                         change="Direct traversal with camera-plane guard in the primary pass")
        print("[prag-direct45]", key, out[rel], flush=True)
    return out
