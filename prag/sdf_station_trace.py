"""SDF cap-only diagnostic, source/ABI checked; no queue logic or guard threshold change."""
from pathlib import Path
import hashlib,json,subprocess
import run16_sdf as sdf
def once(s,a,b):
    if s.count(a)!=1: raise RuntimeError("SDF trace anchor: "+a[:120])
    return s.replace(a,b,1)
def transform(s):
    # Exact original source is digest-verified by build(); check the worker-grid contract before adding trace-only group ID.
    import re
    if re.search(r"\b(?:threadgroup_position_in_grid|threadgroups_per_grid|thread_position_in_grid|threads_per_grid)\b",s):
        raise RuntimeError("SDF grid-dependent source")
    if s.count("dm_mwa_ballot(")!=65: raise RuntimeError("Unexpected SDF subgroup layout")
    s=sdf.transform(s)
    # Select the upstream KK3 active-mask equivalent only in this one affected kernel.
    # Keep always_inline (upstream #3405); do not enable it globally or change archives.
    s=once(s,"    if (is_function_constant_defined(dm_mwa3_fc) && dm_mwa3_fc) return uint4(simd_or(uint(value) << lane), 0u, 0u, 0u);\n    simd_vote vote = simd_ballot(value);\n    return uint4(as_type<uint2>((simd_vote::vote_t)vote), 0u, 0u);","    return uint4(simd_or(uint(value) << lane), 0u, 0u, 0u);")
    s=once(s,"using namespace metal;\n","using namespace metal;\nstatic __attribute__((noinline)) uint prag_sdf_poll(device atomic_uint* p) { return atomic_load_explicit(p, memory_order_relaxed); }\n")
    for flag,idx in (("_10210",512),("_10290",513)):
        ptr="(device atomic_uint*)&(*spvDescriptorSet0.cp_s1)._m0["+flag+" ? "+str(idx)+" : 0]"
        s=once(s,"atomic_load_explicit("+ptr+", memory_order_relaxed)","prag_sdf_poll("+ptr+")")
    s=once(s,"    atomic_uint hit;\n};","    atomic_uint hit;\n    atomic_uint station_claim;\n    uint station_values[12];\n};")
    s=once(s,"device dm_loop_state& dm_loop [[buffer(28)]])","device dm_loop_state& dm_loop [[buffer(28)]], uint3 station_group [[threadgroup_position_in_grid]])")
    old="    } while ((true) && dm_lg_go(dm_lg, dm_loop, 10u) /* dm_loop_site 10: main0 */);"
    new="""        // Identical guard decision; only the lane reaching the hard cap records one diagnostic snapshot.
        if (!dm_lg_go(dm_lg, dm_loop, 10u) /* dm_loop_site 10: main0 */)
        {
            if (dm_lg == 262144u && atomic_fetch_or_explicit(&dm_loop.station_claim, 1u, memory_order_relaxed) == 0u)
            {
                uint offset = (*spvDescriptorSet0.cp_c27)._m0[0].z;
                uint end = (*spvDescriptorSet0.cp_c27)._m0[0].w;
                bool v512 = (ulong(offset) + 512ul) < ulong(end);
                bool v513 = (ulong(offset) + 513ul) < ulong(end);
                dm_loop.station_values[0] = v512 ? atomic_load_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s1)._m0[512], memory_order_relaxed) : 0u;
                dm_loop.station_values[1] = v513 ? atomic_load_explicit((device atomic_uint*)&(*spvDescriptorSet0.cp_s1)._m0[513], memory_order_relaxed) : 0u;
                dm_loop.station_values[2] = uint(_282);
                dm_loop.station_values[3] = uint(_330);
                dm_loop.station_values[4] = offset;
                dm_loop.station_values[5] = end;
                dm_loop.station_values[6] = dm_lg;
                dm_loop.station_values[7] = station_group.x;
                dm_loop.station_values[8] = station_group.y;
                dm_loop.station_values[9] = station_group.z;
                dm_loop.station_values[10] = gl_SubgroupInvocationID;
                dm_loop.station_values[11] = uint(v512) | (uint(v513) << 1);
                atomic_fetch_or_explicit(&dm_loop.station_claim, 2u, memory_order_relaxed);
            }
            break;
        }
    } while (true);"""
    # Move guard evaluation to tail of the loop without changing its invocation count or exit.
    # The recording is reached only upon the existing hard cap, never on normal work.
    s=once(s,old,new)
    if s.count("dm_mwa_ballot(")!=65 or s.count("prag_sdf_poll(")!=3: raise RuntimeError("SDF ballot/poll rewrite mismatch")
    if len(re.findall(r"atomic_fetch_add_explicit\([^\n]*\? 513 : 0\]",s))!=2: raise RuntimeError("SDF activity counter writes changed")
    if s.count("dm_loop_site")!=11 or s.count("atomic_thread_fence(")!=2: raise RuntimeError("SDF control flow/fence mismatch")
    return s
def build(evidence,app,work):
    src=evidence/(sdf.KEY+".metal");ref=evidence/(sdf.KEY+".json")
    if (sdf.digest(src),sdf.digest(ref))!=(sdf.SRC,sdf.REF): raise RuntimeError("SDF evidence digest")
    r=json.loads(ref.read_text())
    if (r["key"],r["chain"],r["stage"],r["entry"],r["threadgroup_size"])!=(sdf.KEY+"_b",sdf.CHAIN,"cs","main0",[32,1,1]): raise RuntimeError("SDF ABI")
    if r.get("drv_reads")!={}: raise RuntimeError("SDF dispatch driver reads changed")
    if not any(x.get("msl_name")=="cp_s1" and x.get("rw") and x.get("off")==288 for x in r["bindings"]): raise RuntimeError("SDF queue binding")
    work.mkdir(parents=True,exist_ok=True); m=work/"sdf-station-trace.metal";m.write_text(transform(src.read_text()))
    air=work/"sdf-station-trace.air";target=work/"sdf-station-trace.metallib"
    subprocess.run(["xcrun","-sdk","iphoneos","metal","-std=metal4.0","-c","-O1","-mios-version-min=26.0","-fmetal-math-mode=relaxed","-fpreserve-invariance","-fwrapv",str(m),"-o",str(air)],check=True)
    subprocess.run(["xcrun","-sdk","iphoneos","metallib",str(air),"-o",str(target)],check=True)
    with target.open("rb") as f:
        if f.read(4)!=b"MTLB": raise RuntimeError("Invalid trace library")
    dest=app/sdf.REL
    if not dest.is_file(): raise RuntimeError("Missing previous SDF override")
    dest.write_bytes(target.read_bytes())
    meta={"sha256":sdf.digest(dest),"source_sha256":sdf.digest(m),"original_source_sha256":sdf.SRC,"reflection_sha256":sdf.REF,"reflection_unchanged":False,"argument_bindings_unchanged":True,"loop_state_bytes":64,"change":"SDF targeted inlined KK3 active mask and out-of-line non-writing queue polls; cap trace retained; host changes worker scheduling only"}
    print("[station] verified diagnostic SDF:",json.dumps(meta),flush=True)
    return sdf.REL,meta
