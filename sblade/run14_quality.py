"""Run 14: preserve the Run 13 shader ABI and guest bytes.
Offline PSOs link already-translated Metal libraries, never retranslate game shaders.
"""
import gzip
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

OBSERVED_COMPUTE = """5aff6c9ed93d145c_b 4e0b6ac184af5f03_b 63762eaf49b828f5_b 9a3b89d1334090ec_b 3412199306d4e801_b fc02e018708b33e9_b 908691a15103a854_b 44b87a978f35cdde_b 21c305c9393a5536_b c7907bd589c55a4e_b 12e12790292dfd94_b a5074f9a4d57e9dc_b 1f94b27d24422b27_b d89a7d594b42a809_b 5071a2c8ca58d2b5_b f2951f2ff465011b_b 29dd6926b874397e_b 503963c29ed7a355_b e6b7066ec6c2a2e1_b 2acd8d56547a55e7_b 989afaf24e988eaa_b b8b94037eacce542_b 6a856cd49206ea2b_b b48ce6bdc68f5f59_b c43a9a1be6b7204f_b 7e0134ee9ea888bc_b 5b0d6ecd3efa7875_b bfcfd95cde6d45b7_b 3310b6f83fe2f595_b 2bf575c1811a62a3_b d90d0b46d53c5735_b 0b64087c4760e04c_b 927e9041e5d906ab_b 7bdecd82ae48c50e_b c4530b7be92d9fda_b 7c6673d3104d5e10_b 382cacca29091443_b 8f8055305ec1fc4c_b 7a4b9762e37d09eb_b 0d547f951c5154fa_b""".split()

def patch_host(engine, replace_one):
    m=engine/"dm/gfx/nvn/nvn_mtl.m"
    # Smaller failure domains. Never accept captures from interrupted compiler epochs.
    replace_one(m, "static int g_arch_period_max = ARCH_PERIOD_MAX;",
        "#if TARGET_OS_IPHONE\nstatic int g_arch_period_max = 64; // Run 17 lost 130 captures in an interrupted epoch; bound lost work\n#else\nstatic int g_arch_period_max = ARCH_PERIOD_MAX;\n#endif")
    replace_one(m, 'cap = e ? MAX(0, atoi(e)) : 1024;', 'cap = e ? MAX(0, atoi(e)) : 2048;')
    replace_one(m, 'n = MIN(n, 2);', 'n = 1; // Run 13 still interrupted on two workers; explicit launcher overrides remain')
    replace_one(m, 'front_progress("Preparing shaders", g_warm_done, lines);', 'front_progress("Preparing shaders and pipelines", g_warm_done, lines);')
    replace_one(m, 'pipeline prebuild: no prebuild pairs (only padding covers or header)', 'pipeline prebuild: no static render pairs; actual render states are warmed from the device and seed manifest')
    # Cheap upstream guard ordering from f4392c29: reject unsuitable passes before expensive binding/alias inspection.
    old='''    if (draw_samples_rt(pr)) SMNO("samples its target");
    for (int i = 0; i < 8; i++) if (R.clear_c[i]) SMNO("clear");
    int cur; if (!sm_rt_slice(&R.rt, &R.rt, &cur) || cur >= 64) { if (R.rt.color[0] && R.rt.has_cview[0]) { const view_t *v = &R.rt.cview[0];
            PD("M %llu no slice merge: targets (n %d, view levels %d layers %d fmt %d target %d=%d, min_layer %d)", g_stat_pass + 1, sm_nc(&R.rt), v->set_levels, v->set_layers, v->set_format, v->set_target, v->target, v->min_layer); } return; }'''
    new=old.split("\n",1)[1]+'\n    if (draw_samples_rt(pr)) SMNO("samples its target");'
    replace_one(m,old,new)
    # Log exact evaluation dimensions, do not reinterpret atlas output or force invalid MetalFX descriptors.
    anchor='    if (!e->sc) MLOG("[RED] DLSS: MetalFX makes no temporal scaler'
    replace_one(m,anchor,'''    if (!e->sc) MLOG("SBlade2iOS scaler diagnostics: content %lux%lu, color backing %lux%lu, depth %lux%lu, motion %lux%lu, output %lux%lu; device scale range %.2f..%.2f",
        (unsigned long)iw, (unsigned long)ih, (unsigned long)col.width, (unsigned long)col.height,
        (unsigned long)dep.width, (unsigned long)dep.height, (unsigned long)mot.width, (unsigned long)mot.height,
        (unsigned long)out.width, (unsigned long)out.height,
        [MTLFXTemporalScalerDescriptor supportedInputContentMinScaleForDevice:g_dev],
        [MTLFXTemporalScalerDescriptor supportedInputContentMaxScaleForDevice:g_dev]);
''' + anchor)
    c=engine/"dm/host/hle_uecvar.c"
    replace_one(c,'void dm_ue_cvar_tick(void) {', '''// Run 14: opt-in lower bound on the registered UE4 float CVar; no hardcoded offsets.
static void sb_screen_percentage_tick(void) {
#if TARGET_OS_IPHONE
    static int initialized, logged; static float target; static uint64_t off;
    if (!initialized) {
        initialized = 1;
        const char *s = getenv("DM_SB_SCREEN_PERCENTAGE");
        target = s ? (float)atof(s) : 0;
        if (!(target >= 60.0f && target <= 75.0f)) { target = 0; return; }
        off = dm_ue_cvar("r.ScreenPercentage");
        if (!off) { LOG("SBlade2iOS: r.ScreenPercentage unavailable; original resolution kept"); target = 0; }
    }
    if (!target) return;
    uint8_t *base = NULL;
    for (int i = 0; i < g_nmod; i++) if (!strcmp(g_mod[i].name, "main")) base = g_mod[i].base;
    uint64_t val = 0;
    if (!base || !rd((uint64_t)(uintptr_t)(base + off + 0x10), &val, sizeof val) || !val || (val & 3)) return;
    for (int c = 0; c < 2; c++) {
        uint32_t *p = (uint32_t *)(uintptr_t)(val + 4 * (uint64_t)c), bits;
        float cur;
        if (!rd((uint64_t)(uintptr_t)p, &bits, sizeof bits)) continue;
        memcpy(&cur, &bits, sizeof cur);
        // Refuse sentinel/automatic, non-finite, or unexpected types; never lower a game-selected higher value.
        if (!(cur >= 25.0f && cur <= 100.0f) || cur >= target) continue;
        memcpy(&bits, &target, sizeof bits);
        dm_guest_write_prepare(p, sizeof *p); __atomic_store_n(p, bits, __ATOMIC_RELAXED);
        if (logged++ < 8) LOG("SBlade2iOS: Unreal r.ScreenPercentage (%s thread) %.1f -> %.1f; actual rendering resolution still game-controlled", c ? "render" : "game", cur, target);
    }
#endif
}
void dm_ue_cvar_tick(void) {
    sb_screen_percentage_tick();''')

def discover_screen_percentage(engine, patches, origdm, app, guest):
    """Discover metadata only; require the original scanner to rediscover two known CVars.
    No guest code/data bytes are changed. Refuse any ambiguity or unexpected layout.
    """
    path=patches/"main.fixups.tsv"
    fix=path.read_text()
    result={"available":False,"reason":"scanner not validated"}
    try:
        sys.path.insert(0,str(engine/"dm/tools"))
        import ue_cvar
        h=dict(re.findall(r"^# ([^\s]+)\s+(0x[0-9a-fA-F]+)\s*$",fix,re.M))
        te,ro,da=(int(h[k],16) for k in ("TEXT_END","RO_OFF","DATA_OFF"))
        raw=(patches/"main.patched.bin").read_bytes()
        assert 0<te<=ro<da<len(raw)
        known=("t.MaxFPS","r.Streaming.PoolSize")
        for n in known:
            off,why=ue_cvar.find(raw,te,ro,da,n)
            if off is None or off!=int(h["UE_CVAR:"+n],16):
                raise ValueError("rewritten-image scanner did not reproduce "+n+": "+why)
        off,why=ue_cvar.find(raw,te,ro,da,"r.ScreenPercentage")
        if off is None or off<da or off+0x18>guest["main"]["section_bytes"][0]+guest["main"]["section_bytes"][1] or off%8:
            raise ValueError("r.ScreenPercentage registration not proven: "+why)
        if len(re.findall(r"^# UE_CVAR:",fix,re.M))>=8 or "UE_CVAR:r.ScreenPercentage" in fix:
            raise ValueError("CVar metadata capacity or duplicate")
        line="# UE_CVAR:r.ScreenPercentage\t"+hex(off)+"\n"
        # Loader consumes headers before the fixup body; prepend rather than append.
        new=line+fix
        for dst in (path,origdm/"main.fixups.tsv",app/"dm/main.fixups.tsv"):
            dst.write_text(new)
        result={"available":True,"offset":hex(off),"validated_against":list(known)}
    except (AssertionError,KeyError,ValueError,ImportError) as e:
        result["reason"]=str(e) or "layout verification failed"
    print("[SBlade2iOS] resolution metadata:",json.dumps(result),flush=True)
    return result

def manifest_text(path):
    raw=path.read_bytes()
    return (gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw).decode("utf-8")

def prepare_pso(engine, work, app, profile, chain, cmd):
    """Build a bounded A19 Pro archive using real Stellar Blade data.
    The full seed remains available for the device's memory-bounded prewarm.
    """
    dm=app/"dm"
    seed=next((dm/n for n in ("pso_manifest.tsv.gz","pso_manifest.tsv") if (dm/n).is_file()),None)
    if seed is None:
        seed=next((profile/n for n in ("pso_manifest.tsv.gz","pso_manifest.tsv") if (profile/n).is_file()),None)
        if seed is not None:
            shutil.copy2(seed,dm/seed.name)
            seed=dm/seed.name
    seed_rows=manifest_text(seed).splitlines() if seed else []
    map_rows=[r.split("\t") for r in (dm/"shader_map.tsv").read_text().splitlines()]
    known={r[3]+"_b" for r in map_rows if len(r)>3 and r[2]=="compute"}
    seeds=[r.split("\t")[1] for r in seed_rows if r.startswith("C\t") and len(r.split("\t"))>=2]
    requested=list(dict.fromkeys(k for k in OBSERVED_COMPUTE+seeds if k in known))[:192]
    if not requested:
        raise RuntimeError("No matching observed or seed compute keys in the exact shader map")
    selected=work/"run14-compute-manifest.tsv"
    selected.write_text("".join("C\t"+k+"\n" for k in requested))
    pairs=[dm/n for n in ("shader_pairs.tsv","pso_pairs.tsv") if (dm/n).is_file()]
    if not pairs or not any(p.stat().st_size for p in pairs):
        # No synthetic render states; a header explicitly describes the lack of pairs.
        blank=work/"run14-no-render-pairs.tsv"; blank.write_text("# No verified static render pairs\n"); pairs=[blank]
    dest=work/"run14-offline-pso"
    log=work/"logs/run14-offline-pso.log"
    argv=[sys.executable,engine/"dm/gfx/tools/pso_offline.py","--msl",app/"msl"/("b-"+chain+".img"),"--out",dest,
          "--work",work/"run14-pso-work","--manifest",selected,"--depth","zero","--gpu","g18p","--platform","ios","--os-min","26.0","--batch-size","64","--jobs","1"]
    for p in pairs: argv+=["--pairs",p]
    report={"requested_compute":len(requested),"observed_compute_matches":sum(k in known for k in OBSERVED_COMPUTE),
            "seed_rows":sum(r.startswith(("R\t","C\t","M\t")) for r in seed_rows),"seed_name":seed.name if seed else None,
            "gpu":"applegpu_g18p","shader_chain":chain,"bundled":False}
    try:
        cmd(argv+["--script-only"],log=log)
        plan=json.loads((work/"run14-pso-work/bases.mtl4-json").read_text())["pipeline_descriptors"]
        report["planned_render"]=len(plan.get("render_pipeline_descriptors",[]))
        report["planned_compute"]=len(plan.get("compute_pipeline_descriptors",[]))
        if not report["planned_compute"] and not report["planned_render"]: raise RuntimeError("No valid pipeline descriptors")
        cmd(argv,log=log)
        archives=sorted(dest.glob("applegpu_g18p*.mtl4a"))
        if not archives or not all(p.stat().st_size>1024 for p in archives):
            raise RuntimeError("No usable offline archive generated")
        stamp=(dest/"prebuilt.tsv").read_text()
        if "chain\t"+chain+"\n" not in stamp or "depth\tnear=0\n" not in stamp:
            raise RuntimeError("Archive chain/depth mismatch")
        total=sum(p.stat().st_size for p in archives)
        if total>384*1024**2: raise RuntimeError("Archive exceeds 384 MiB incremental budget")
        if (app/"pso").exists(): raise RuntimeError("Original IPA already has a pipeline bundle; refusing overwrite")
        (app/"pso").mkdir()
        for p in [*archives,dest/"prebuilt.tsv",dest/"archive.tsv",dest/"rest_pairs.tsv"]:
            if p.is_file(): shutil.copy2(p,app/"pso"/p.name)
        report.update(bundled=True,archive_bytes=total,archive_files=[p.name for p in archives],archive_report=(dest/"archive.tsv").read_text())
    except (RuntimeError,OSError,KeyError,ValueError) as e:
        # Explicitly report the optional offline compiler failure. Preserve the working device-side prewarm.
        report["failure"]=str(e)
        print("[SBlade2iOS] OFFLINE PSO NOT BUNDLED:",e,flush=True)
    (work/"logs/run14-pso-report.json").write_text(json.dumps(report,indent=2))
    print("[SBlade2iOS] offline PSO:",json.dumps(report),flush=True)
    return report
