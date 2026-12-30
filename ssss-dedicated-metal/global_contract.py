"""Global compatibility pass: bounded AOT table coverage and real GPU resources."""
import shutil
from pathlib import Path
H=Path(__file__).resolve().parent
def rep(s,a,b,count=1):
    if s.count(a)!=count:raise RuntimeError("Global contract seam changed: "+a[:140])
    return s.replace(a,b)
def aot_global(root):
    host=root/"ssss-host"
    shutil.copyfile(H/"global_switch_scan.py",host/"global_switch_scan.py")
    p=host/"native_recovery.py";s=p.read_text()
    a="        self.lib=I.R/\"libssss_aot.a\";"
    s=rep(s,a,'''        from global_switch_scan import scan
        self.ssss_switches=scan(self)
'''+a)
    a='''            if i.group(capstone.CS_GRP_JUMP) or m.startswith("loop"):
                if i.operands'''
    s=rep(s,a,'''            if a in self.ssss_switches:
                q.extend(self.ssss_switches[a][1]);continue
'''+a)
    a='''            out.append(f"L_{a:08X}: ;")
            try:'''
    s=rep(s,a,r'''            out.append(f"L_{a:08X}: ;")
            if a in self.ssss_switches:
                reg,cases=self.ssss_switches[a]
                out.append("switch(c->"+reg+"){")
                for index,target in enumerate(cases):
                    if target in labels:out.append(f"case {index}:goto L_{target:08X};")
                    else:deps.add(target);out.append(f"case {index}:dispatch_jmp(c,0x{target:08X}u);return;")
                out.append(f'default:fprintf(stderr,"AOT_INVALID_SWITCH_INDEX {a:08x}\\n");abort();}}')
                continue
            try:''')
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"aot_discover.py";s=p.read_text()
    s=rep(s,"MAX_OPTIONAL=1024","MAX_OPTIONAL=4096")
    s=rep(s,"MAX_CLOSURE=4096","MAX_CLOSURE=12288")
    a="    seeds=list(dict.fromkeys(loading+seeds+broader))[:MAX_OPTIONAL]"
    s=rep(s,a,'''    from global_switch_scan import FAMILY,FAMILY_CASES,COLLISION_REQUIRED
    switch_cases=sorted(c for c in {c for _,v in recovery.ssss_switches.values() for c in v}-recovery.known if recovery.code(c)[:1]!=b"\\xcc")
    # Audit entire PE, then prioritize direct-call gaps and verified switch
    # destinations over the less certain relocation-backed method candidates.
    seeds=list(dict.fromkeys(loading+list(FAMILY)+list(FAMILY_CASES)+list(COLLISION_REQUIRED)+broader+switch_cases+seeds))[:MAX_OPTIONAL]
    report["verified_switch_tables"]=len(recovery.ssss_switches)
    report["verified_switch_destinations"]=len({c for _,v in recovery.ssss_switches.values() for c in v})
    report["missing_switch_destinations"]=len(switch_cases)
    report["switch_destinations_selected"]=sum(c in seeds for c in switch_cases)
    report["switch_table_map"]={f"{a:08x}":{"register":reg,"cases":[f"{c:08x}" for c in v]} for a,(reg,v) in recovery.ssss_switches.items()}''')
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"smoke.py";s=p.read_text()
    s=rep(s,"    from device_transition_audit import SWITCH_CASES","    from device_transition_audit import SWITCH_CASES\n    from global_switch_scan import FAMILY,FAMILY_CASES,COLLISION_REQUIRED")
    s=rep(s,"recovery.recover_many(OBSERVED+SWITCH_CASES,candidates)","recovery.recover_many(OBSERVED+SWITCH_CASES+FAMILY+FAMILY_CASES+COLLISION_REQUIRED,candidates)")
    s=rep(s,"recovery.recover_many(OBSERVED+SWITCH_CASES)","recovery.recover_many(OBSERVED+SWITCH_CASES+FAMILY+FAMILY_CASES+COLLISION_REQUIRED)")
    compile(s,str(p),"exec");p.write_text(s)
    p=host/"aot_bridge.c";s=p.read_text()
    a="void dispatch(CPU*c,uint32_t a){"
    s=rep(s,a,'''static int ssss_navigation_boundary=0;
int ssss_navigation_ready(void){return __atomic_load_n(&ssss_navigation_boundary,__ATOMIC_ACQUIRE);}
'''+a)
    a="        if(a==0x00c77ab0u||a==0x006f8670u){"
    s=rep(s,a,a+"\n            if(a==0x006f8670u)__atomic_store_n(&ssss_navigation_boundary,1,__ATOMIC_RELEASE);")
    a="        if(a==0x00c77ab0u||a==0x006f8670u){"
    s=rep(s,a,'''        if(a==0x00c2bfdcu){static _Thread_local int reported;if(!reported){reported=1;fprintf(stderr,"SSSS_BATTLE_NATIVE_RETURN 00c2bfdc\\n");fflush(stderr);}}
'''+a)
    p.write_text(s)
    p=root/"ssss-first-frame/probe.py";s=p.read_text()
    s=rep(s,"loading_return_frame=0","loading_return_frame=0;replay_done=None;replay_frame=0;replay_steps=set();battle_frame=None;battle_images=set();press_receipts=set();release_receipts=set();mode_verified=False")
    a='                    if bad.search(line):fatal=line.strip()'
    s=rep(s,a,a+'''
                    if "AOT_INVALID_SWITCH_INDEX" in line:fatal=line.strip()
                    if "SSSS_NAVIGATION_INPUT_UNREAD" in line or "SSSS_NAVIGATION_SCENE_NOT_LOCAL" in line:fatal=line.strip()
                    if (step:=re.search(r"SSSS_NAVIGATION_RECEIPT_PRESS step=(\\d+)",line)):press_receipts.add(int(step.group(1)))
                    if (step:=re.search(r"SSSS_NAVIGATION_RECEIPT_RELEASE step=(\\d+)",line)):release_receipts.add(int(step.group(1)))
                    if (step:=re.search(r"SSSS_NAVIGATION_STEP_ACK step=(\\d+)",line)):replay_steps.add(int(step.group(1)))
                    if "d3d9: CreateDevice 1280x720," in line:mode_verified=True
                    if "SSSS_BATTLE_NATIVE_RETURN 00c2bfdc" in line and battle_frame is None:battle_frame=last_frame
                    if "SSSS_NAVIGATION_REPLAY_DONE last_step=15" in line and replay_steps==press_receipts==release_receipts==set(range(16)):
                        replay_done=time.monotonic();replay_frame=last_frame;late_frame=False''')
    s=rep(s,"and n>loading_return_frame:late_frame=True","and n>loading_return_frame and replay_done is not None and time.monotonic()-replay_done>=8 and n>replay_frame and battle_frame is not None and n>battle_frame and lit>=pixels//5 and mode_verified and (w,h)==(1280,720):\n                                battle_images.add(sig);late_frame=len(battle_images)>=4")
    s=rep(s,"minimum_frame_hold_seconds=25,","minimum_frame_hold_seconds=25,navigation_replay_completed=replay_done is not None,navigation_steps=len(replay_steps),battle_native_returned=battle_frame is not None,battle_visible_distinct_frames=len(battle_images),input_press_receipts=len(press_receipts),input_release_receipts=len(release_receipts),guest_720p_verified=mode_verified,")
    compile(s,str(p),"exec");p.write_text(s)
    p=root/"ssss-metal-validation/gate.py";s=p.read_text()
    a="    if real.get(\"ios_archive_sha256\")!=sha:f.append(\"Metal archive mismatch\")"
    s=rep(s,a,a+'''
    if real.get("navigation_replay_completed") is not True or real.get("navigation_steps")!=16 or "SSSS_NAVIGATION_REPLAY_DONE last_step=15" not in log:
        f.append("real virtual-pad replay not completed")
    if "SSSS_NAVIGATION_SCENE_LOCAL_VERIFIED" not in log:
        f.append("local battle menu was not verified visually")
    if real.get("input_press_receipts")!=16 or real.get("input_release_receipts")!=16:
        f.append("guest did not acknowledge every press and release")
    if real.get("guest_720p_verified") is not True:
        f.append("requested 1280x720 guest resolution not verified")
    if not real.get("battle_native_returned") or real.get("battle_visible_distinct_frames",0)<4 or "SSSS_BATTLE_NATIVE_RETURN 00c2bfdc" not in log:
        f.append("No real visible frame sequence after exact Build24 battle failure")''')
    s=rep(s,"|AOT_INVALID_FALLTHROUGH|","|AOT_INVALID_FALLTHROUGH|AOT_INVALID_SWITCH_INDEX|SSSS_NAVIGATION_INPUT_UNREAD|SSSS_NAVIGATION_SCENE_NOT_LOCAL|")
    compile(s,str(p),"exec");p.write_text(s)
    print("SSSS_GLOBAL_AOT_AND_NAVIGATION_READY",flush=True)

def graphics_global(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"#include <unordered_map>","#include <unordered_map>\n#include <unordered_set>")
    a="static void gpu_after_unlock(ComObj *o, uint32_t lo, uint32_t hi);"
    s=rep(s,a,a+"\n// CPU data authored even before the first GPU mirror exists.\nstatic std::unordered_set<uint32_t> ssss_cpu_authored;")
    a="    m.any_dirty = !d.usage && n;"
    s=rep(s,a,a+'''
    // A render target can be CPU-filled before its first use as a GPU
    // attachment. Do not discard that actual image at mirror creation.
    if(!(d.usage&HOST_D9_USAGE_DEPTH))for(uint32_t slot=0;slot<n;++slot){
        ComObj*surface=slot_surface(o,slot);
        if(surface&&ssss_cpu_authored.count(surface->id)){
            m.cpu_dirty[slot]=1;m.any_dirty=true;
        }
    }''')
    a="static void gpu_after_unlock(ComObj *o, uint32_t lo, uint32_t hi) {\n    if (!o)\n        return;"
    s=rep(s,a,a+"\n    if(o->kind==K_D3D9SURFACE&&hi>lo)ssss_cpu_authored.insert(o->id);")
    a="static void gpu_drawn_into(ComObj *s) {\n    if (!s)\n        return;"
    s=rep(s,a,a+"\n    ssss_cpu_authored.erase(s->id);")
    s=rep(s,"static void gpu_forget(ComObj *o) {\n","static void gpu_forget(ComObj *o) {\n    ssss_cpu_authored.erase(o->id);\n")
    # A surface bound as a sampler must use the parent texture's GPU
    # resource identity, not a second mirror that receives no uploads.
    a="        gpu_sync(tex);\n        d.sampler_texture[s] = tex->id;"
    s=rep(s,a,'''        uint32_t slot=0;
        ComObj*owner=com_get(mirror_slot(tex,&slot));
        if(owner){gpu_sync(owner);d.sampler_texture[s]=owner->id;}''',2)
    p.write_text(s)

    p=k/"host/gpu/metal/d3d9_metal.mm";s=p.read_text()
    a="    id<MTLTexture> linear_sample = nil, srgb_sample = nil;"
    s=rep(s,a,a+"\n    id<MTLTexture> feedback_texture = nil;")
    a='''        if (!ensure_pass(active_target)) {
            skip("no render pass");
            return;
        }
        count_query();
'''
    s=rep(s,a,"")
    a="        d9msl::PixelVariant variant;"
    s=rep(s,a,r'''        // D3D9 game binds a render target as a sampled input in a
        // subsequent operation. Metal cannot sample an active attachment.
        // End/resolve the old pass, copy the actual pixels, then resume.
        id<MTLTexture> feedback[16]={};
        uint32_t feedback_mask=d9msl::pixel_sampler_mask(pp);
        for(uint32_t stage=0;stage<16;++stage){
            if(!(feedback_mask>>stage&1)||!d.sampler_texture[stage])continue;
            const uint32_t texture_id=d.sampler_texture[stage];
            bool alias=false;
            for(auto &target:active_target.color)if(target.id==texture_id)alias=true;
            if(!alias)continue;
            for(uint32_t old=0;old<stage;++old)
                if(d.sampler_texture[old]==texture_id&&feedback[old]){feedback[stage]=feedback[old];break;}
            if(!feedback[stage])if(Tex*t=tex_ptr(texture_id)){
                id<MTLTexture> snap=ssss_feedback_copy(*t);
                if(snap){
                    Tex sampled{};sampled.desc=t->desc;sampled.texture=snap;
                    feedback[stage]=ssss_sample_view(sampled,d.sampler_state[stage*14+11]!=0);
                }
            }
        }
        if (!ensure_pass(active_target)) {
            skip("no render pass");
            return;
        }
        count_query();
'''+a)
    a="            id<MTLTexture> tex = t ? t->texture : nil;"
    s=rep(s,a,"            id<MTLTexture> tex = feedback[s] ? feedback[s] : (t ? t->texture : nil);")
    s=rep(s,"                tex=ssss_sample_view(*t,d.sampler_state[s*14+11]!=0);","                if(!feedback[s])tex=ssss_sample_view(*t,d.sampler_state[s*14+11]!=0);")
    a="    id<MTLTexture> ssss_sample_view(Tex&t,bool srgb){"
    s=rep(s,a,r'''    id<MTLTexture> ssss_feedback_copy(Tex&t){
        id<MTLTexture> src=t.texture;
        if(!src||t.depth||t.cube||src.textureType!=MTLTextureType2D)return nil;
        end_pass();begin_frame();
        if(!t.feedback_texture){
            MTLTextureDescriptor*td=[MTLTextureDescriptor texture2DDescriptorWithPixelFormat:src.pixelFormat
                width:src.width height:src.height mipmapped:src.mipmapLevelCount>1];
            td.mipmapLevelCount=src.mipmapLevelCount;
            td.storageMode=MTLStorageModePrivate;
            td.usage=MTLTextureUsageShaderRead|MTLTextureUsagePixelFormatView;
            t.feedback_texture=[mtl_ newTextureWithDescriptor:td];
        }
        id<MTLTexture> dst=t.feedback_texture;
        if(!dst)return nil;
        id<MTLBlitCommandEncoder> blit=[cmd_ blitCommandEncoder];
        if(!blit)return nil;
        for(NSUInteger level=0;level<src.mipmapLevelCount;++level){
            MTLSize size=MTLSizeMake(std::max<NSUInteger>(1,src.width>>level),std::max<NSUInteger>(1,src.height>>level),1);
            [blit copyFromTexture:src sourceSlice:0 sourceLevel:level sourceOrigin:MTLOriginMake(0,0,0)
                sourceSize:size toTexture:dst destinationSlice:0 destinationLevel:level destinationOrigin:MTLOriginMake(0,0,0)];
        }
        [blit endEncoding];t.used=serial_;
        static unsigned traces=0;if(traces++<32)fprintf(stderr,"SSSS_RENDER_FEEDBACK_COPIED id=%u size=%lux%lu\n",t.desc.id,(unsigned long)src.width,(unsigned long)src.height);
        return dst;
    }
'''+a)
    # Metal allocations of private depth/stencil storage have undefined
    # contents. Establish initial D3D depth=1, stencil=0 once, not on every draw.
    a="        index_texture(d.id, &t);"
    s=rep(s,a,'''        if(t.depth&&t.texture){ssss_initialize_depth(t.texture);if(t.msaa)ssss_initialize_depth(t.msaa);}
'''+a)
    a="        fitted_depth_[key] = t;"
    s=rep(s,a,"        if(t)ssss_initialize_depth(t);\n"+a)
    a="    void begin_frame() {"
    s=rep(s,a,'''    void ssss_initialize_depth(id<MTLTexture> tex){
        if(!tex)return;
        begin_frame();
        MTLRenderPassDescriptor*rp=[MTLRenderPassDescriptor renderPassDescriptor];
        rp.depthAttachment.texture=tex;rp.depthAttachment.loadAction=MTLLoadActionClear;
        rp.depthAttachment.clearDepth=1.0;rp.depthAttachment.storeAction=MTLStoreActionStore;
        rp.stencilAttachment.texture=tex;rp.stencilAttachment.loadAction=MTLLoadActionClear;
        rp.stencilAttachment.clearStencil=0;rp.stencilAttachment.storeAction=MTLStoreActionStore;
        id<MTLRenderCommandEncoder> clear=[cmd_ renderCommandEncoderWithDescriptor:rp];
        [clear endEncoding];
    }
'''+a)
    p.write_text(s)
    print("SSSS_GLOBAL_GRAPHICS_READY: initial CPU data, parent texture identity, feedback copies, defined depth",flush=True)
