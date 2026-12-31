"""Collect actual readbacks privately and instrument both local and dispatched
collision-case execution. Never change guest registers, branch choices, or
release criteria. All image capture requires the CI-only environment."""
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Visual audit seam changed: "+a[:140])
    return s.replace(a,b,1)
def kit(k):
    import shutil
    from pathlib import Path
    shutil.copyfile(Path(__file__).with_name("menu-scene.h"),k/"host/ssss_menu_scene.h")
    p=k/"host/gpu/d3d9_host.cpp";s=p.read_text()
    s=rep(s,'#include "d3d9_backend.h"',r'''#include "d3d9_backend.h"
#include "../ssss_menu_scene.h"
#include <atomic>
static std::atomic<unsigned> ssss_menu_scene{0};
extern "C" unsigned ssss_visual_scene(void){
    return ssss_menu_scene.load(std::memory_order_acquire);
}''')
    a="                uint64_t hash=14695981039346656037ull;"
    s=rep(s,a,r'''                // Reuse the completed real RGB readback; no extra GPU transfer.
                // Captures go only to an absolute runner-temp path supplied by CI.
                static unsigned captured=0;
                const char*dir=std::getenv("RECOMP_SSSS_VISUAL_DIR");
                if(dir&&*dir){
                    unsigned scene=ssss_menu::classify_rgb(rgb.data(),w,h);
                    unsigned prev=ssss_menu_scene.exchange(scene,std::memory_order_release);
                    if(scene&&scene!=prev)fprintf(stderr,"SSSS_VISUAL_MENU_SCENE frame=%llu scene=%u\n",(unsigned long long)presents,scene);
                }
                if(dir&&*dir&&((presents<=4500&&presents%45==0)||(presents>4500&&presents%90==0))&&captured<180){
                    const uint32_t tw=std::min(w,640u),th=std::max(1u,uint32_t(uint64_t(h)*tw/w));
                    std::vector<uint8_t> small(size_t(tw)*th*3);
                    for(uint32_t y=0;y<th;++y)for(uint32_t x=0;x<tw;++x){
                        size_t src=(size_t(uint64_t(y)*h/th)*w+uint64_t(x)*w/tw)*3;
                        size_t dst=(size_t(y)*tw+x)*3;
                        memcpy(small.data()+dst,rgb.data()+src,3);
                    }
                    char path[4096];
                    int len=snprintf(path,sizeof path,"%s/frame-%08llu.ppm",dir,(unsigned long long)presents);
                    if(len>0&&size_t(len)<sizeof path)if(FILE*f=fopen(path,"wb")){
                        bool ok=fprintf(f,"P6\n%u %u\n255\n",tw,th)>0;
                        ok=fwrite(small.data(),1,small.size(),f)==small.size()&&ok;
                        ok=fclose(f)==0&&ok;
                        if(ok){++captured;fprintf(stderr,"SSSS_PRIVATE_VISUAL_CAPTURE frame=%llu size=%ux%u\n",(unsigned long long)presents,tw,th);}
                        else std::remove(path);
                    }
                }
'''+a)
    p.write_text(s)
    # Existing device-only sampled-black audit is now also available in the
    # dedicated real-Metal CI run. Production iOS behavior stays unchanged.
    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="""#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(presents_%120==1)ssss_frame_health();
#endif"""
    s=rep(s,a,"""#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        // Pixel readbacks are diagnostic, not gameplay work. The normal
        // device path must not block on waitUntilCompleted every 120 frames.
        if(recomp_env("SSSS_DEVICE_GPU_AUDIT")&&presents_%120==1)ssss_frame_health();
#else
        if(recomp_env("SSSS_FIRST_FRAME")&&presents_%120==1)ssss_frame_health();
#endif""")
    a="""#if defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
        if(ssss_black_run_>=2&&ssss_black_draws_<48){"""
    s=rep(s,a,"""        if(ssss_black_run_>=2&&ssss_black_draws_<48){""")
    # The matching endif is immediately after this exact bounded trace.
    a="""d.sampler_texture[4],d.sampler_texture[5],d.sampler_texture[6],d.sampler_texture[7],d.pconst_count);
            }
        }
#endif"""
    s=rep(s,a,a.removesuffix("\n#endif"))
    p.write_text(s)
    print("SSSS_PRIVATE_VISUAL_AND_GPU_AUDIT_READY",flush=True)
def native(root):
    p=root/"ssss-host/native_recovery.py";s=p.read_text()
    a='        labels=set(ins);out=[f"void L_{entry:08X}(CPU*c){{",f"goto L_{entry:08X};"]'
    s=rep(s,a,a+'''
        if 0x00c2bfdc in labels:out.insert(1,"int ssss_case_seen=0;")''')
    a='            out.append(f"L_{a:08X}: ;")'
    s=rep(s,a,a+r'''
            if a in (0x00c2bfdc,0x00c2c0dd,0x00c2bfc1,0x00c2bf62,0x00c2c242):
                out.append(f'{{static _Thread_local int reported;if(!reported){{reported=1;fprintf(stderr,"SSSS_COLLISION_CASE_ENTER {a:08x} root={entry:08x}\\n");fflush(stderr);}}}}')
            if a==0x00c2bfdc:out.append("ssss_case_seen=1;")''')
    a="            out.extend(statements);nxt=a+i.size"
    s=rep(s,a,r'''            if a==0x00c2c278 and 0x00c2bfdc in labels:
                # Verified PE shared epilogue RET. Insert only after the
                # translated stack adjustment, immediately before C return.
                if statements!=["c->esp += 4; return;"]:
                    raise ValueError("Unexpected collision epilogue translation")
                statements=[r'c->esp += 4; if(ssss_case_seen){static _Thread_local int reported;if(!reported){reported=1;fprintf(stderr,"SSSS_BATTLE_NATIVE_RETURN 00c2bfdc local-epilogue\n");fflush(stderr);}} return;']
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-first-frame/probe.py";s=p.read_text()
    a='    log=O/"first-frame-metal.log"'
    s=rep(s,a,'''    visual_dir=R/"visual-audit"/str(time.time_ns())
    visual_dir.mkdir(parents=True,exist_ok=False)
    env["RECOMP_SSSS_VISUAL_DIR"]=str(visual_dir)
    shader_dir=visual_dir/"shaders";shader_dir.mkdir()
    env["RECOMP_D3D9_SHADER_DUMP"]=str(shader_dir)
    env["RECOMP_D3D9_STATS"]="1"
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-aot-closure/metal-retry.py";s=p.read_text()
    a='            raise SystemExit("Metal probe failed for a non-recoverable reason: "+(fatal or "no qualifying live nonblack frames"))'
    s=rep(s,a,'''            evidence={key:data.get(key) for key in ("fatal","guest_720p_verified","navigation_steps",
                "input_press_receipts","input_release_receipts","battle_native_returned","battle_visible_distinct_frames",
                "last_nonblack_frame","elapsed_seconds")}
            print("SSSS_METAL_GATE_BLOCKERS",json.dumps(evidence),flush=True)
'''+a)
    compile(s,str(p),"exec");p.write_text(s)
    print("SSSS_COLLISION_LOCAL_PATH_TRACE_READY",flush=True)
