"""Restore proven user-facing and isolated performance changes on the new host.
Each group is transactional and exact-anchored. Missing anchors fail the
consolidation rather than silently exposing nonfunctional settings."""
import json,sys
from pathlib import Path
import consolidation_inventory as inv
import perf60,perf62,quality_neon
ROOT=Path(__file__).resolve().parent
def need(x,m):
    if not x:raise RuntimeError(m)
def group(engine,name,rows):
    buffers={};states=[]
    for p,a,b in rows:
        if p not in buffers:buffers[p]=(engine/p).read_text()
        s=buffers[p]
        if s.count(b)==1:states.append("already-exact")
        else:
            need(s.count(a)==1,name+": changed anchor "+p+" "+a[:120])
            buffers[p]=s.replace(a,b,1);states.append("applied")
    for p,s in buffers.items():(engine/p).write_text(s)
    print("[consolidation host]",name,states,flush=True)
    return {"group":name,"states":states}
def pick(name,ids):return [inv.rows(name)[i] for i in ids]
def apply(engine):
    done=[]
    # Recompile host's own shaders only. Preserve guest chain.
    group_rows=pick("perf52_hunks.json",[2,3,4])+pick("perf58_hunks.json",[1,2,3])+pick("perf60_hunks.json",[5])
    done.append(group(engine,"SDR lift and optional edge filter, including direct-present bypass guard",group_rows))
    (engine/"dm/ios/Sources/prag_present_size.h").write_text(perf60.HEADER)
    done.append(group(engine,"actual output drawable tiers and actual dimension logs",pick("perf60_hunks.json",[0,1,2,3,4])))
    done.append(group(engine,"thermal FrameGen fallback",pick("perf53_hunks.json",[0,1])))
    done.append(group(engine,"finite median network",pick("perf54_hunks.json",[3])))
    # Execute original native NEON/scalar regression on the selected engine.
    def once(s,a,b):
        need(s.count(a)==1,"quality anchor differs")
        return s.replace(a,b,1)
    quality_neon.apply(engine,once)
    done.append({"group":"NEON index scan and MetalFX diagnostic","test":"quality_neon.apply regression"})
    # The SDK notification interface survived the engine update. Reuse the
    # validated controller, not the discarded DLSS percentage suggestion.
    (engine/"dm/host/prag_adapt.h").write_text(perf62.HEADER)
    done.append(group(engine,"SDK scale notification controller",pick("perf62_hunks.json",range(7))))
    p="dm/gfx/nvn/nvn_mtl.m"
    anchor="static dlss_scaler *dlss_scaler_for("
    body=r'''#include "../../host/prag_adapt.h"
static void prag_consolidated_adapt(NSUInteger iw,NSUInteger ih,NSUInteger ow,NSUInteger oh) {
    const char *e=getenv("DM_PRAG_ADAPT");
    if (!e || (strcmp(e,"30") && strcmp(e,"60"))) return;
    static uint64_t last=UINT64_MAX;
    uint64_t f=atomic_load(&g_cur_frame);
    if (last!=UINT64_MAX && (f<last || f-last<120)) return;
    last=f;
    double samples[30]; unsigned n=0;
    for (uint64_t d=8;d<38 && f>d;d++) { double v=mtl_gpu_ms(f-d); if(v>0) samples[n++]=v; }
    if(n>=20) {
        extern void prag_gfx_adapt(double,int);
        NSProcessInfo *pi=[NSProcessInfo processInfo];
        double p90=prag_gpu_p90(samples,n);
        prag_gfx_adapt(p90,pi.thermalState>=NSProcessInfoThermalStateSerious || pi.lowPowerModeEnabled);
        MLOG("[prag-adapt] native=%lux%lu output=%lux%lu n=%u p90=%.2f ms",(unsigned long)iw,(unsigned long)ih,(unsigned long)ow,(unsigned long)oh,n,p90);
    }
}
'''
    a="    dlss_retire_drain();\n    NSUInteger ow, oh; dlss_output_size(c, out, &ow, &oh);"
    done.append(group(engine,"completed-frame adaptive sampling",[(p,anchor,body+anchor),(p,a,a+"\n    prag_consolidated_adapt(iw,ih,ow,oh);")]))
    # Keep the original notification/host guards in tests, independent of GPU.
    import tempfile,subprocess,os
    with tempfile.TemporaryDirectory() as d:
        t=Path(d);c=t/"test.c"
        c.write_text('#include <assert.h>\n#include "prag_adapt.h"\n#include "prag_present_size.h"\nint main(void){int w,h;assert(prag_present_size("2160",&w,&h)&&w==3840&&h==2160);assert(prag_present_size("480",&w,&h)&&w==854&&h==480);prag_adapt_state s={0};assert(prag_adapt_step(&s,0,30,16.67,0,4000000000ull)==0);assert(prag_adapt_step(&s,0,30,16.67,0,5000000000ull)==1);double a[]={3,2,1,9,8,7,6,5,4,10};assert(prag_gpu_p90(a,10)==9);return 0;}\n')
        env=os.environ.copy()
        for k in ("IPHONEOS_DEPLOYMENT_TARGET","SDKROOT","MACOSX_DEPLOYMENT_TARGET"):env.pop(k,None)
        cc=["xcrun","--sdk","macosx","clang"] if sys.platform=="darwin" else ["cc"]
        subprocess.run(cc+["-std=c11","-I",str(engine/"dm/host"),"-I",str(engine/"dm/ios/Sources"),str(c),"-o",str(t/"test")],env=env,check=True)
        subprocess.run([str(t/"test")],env=env,check=True)
    print("Consolidated drawable/adaptive controller checks PASS",flush=True)
    return done
def launcher(config):
    import prag_defaults as legacy
    cfg=json.loads(config.read_text())
    # Only restore controls with a corresponding implementation in apply().
    keep={"DM_DISPLAY_RES","DM_PRAG_ADAPT","DM_GFX_SCALE","DM_PRAG_EDGE_AA","DM_PRAG_BRIGHTNESS","DM_PRAG_FG_GUARD"}
    defaults={"DM_PRAG_ADAPT":"0","DM_PRAG_BRIGHTNESS":"0","DM_PRAG_EDGE_AA":"0"}
    rows=[x.copy() for x in legacy.ROWS if x["env"] in keep]
    for x in rows:
        if x["env"] in defaults:x["default"]=defaults[x["env"]]
    # Some historical controls were appended outside legacy.ROWS. Define
    # them explicitly against the host implementation actually applied.
    by={x["env"]:x for x in rows}
    def choice(k,label,note,v,opts):
        by[k]={"env":k,"kind":"choice","label":label,"note":note,"default":v,"section":"Game","level":"basic","options":opts}
    choice("DM_DISPLAY_RES","Resolução de saída","Canvas de apresentação; não equivale à resolução 3D interna.","720",[["auto","Automática"],["480","SD"],["720","HD"],["1080","Full HD"],["1440","2K"],["2160","4K"]])
    choice("DM_PRAG_ADAPT","Resolução adaptativa","Ajuste via notificação SDK; depende da aceitação do jogo.","0",[["0","Desativada"],["30","Meta 30 FPS"],["60","Meta 60 FPS"]])
    choice("DM_GFX_SCALE","Qualidade interna","Orçamento gráfico solicitado ao jogo.","1",[["0","Original"],["1","Reduzido"],["2","Mínimo"]])
    choice("DM_PRAG_BRIGHTNESS","Luminosidade SDR","Curva opcional; não altera HDR.","0",[["0","Original"],["1","Moderada"],["2","Forte"]])
    by["DM_PRAG_FG_GUARD"]={"env":"DM_PRAG_FG_GUARD","kind":"toggle","label":"Proteção térmica do FrameGen","note":"Suspende apenas os quadros sintetizados quando necessário.","default":"1","section":"Game","level":"advanced"}
    cfg["settings"]=[x for x in cfg["settings"] if x["env"] not in keep]+list(by.values())
    config.write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+"\n")
