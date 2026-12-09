#!/usr/bin/env python3
"""Native SBlade2iOS host relink from the *existing*, successfully built IPA.

No NUP, RomFS, shader translation, or game-code rewrite. Extracts the exact
ARM64 rewritten guest pages from the old Mach-O embedded sections and links
them with source-level X1/X2/X3 runtime backports on the pinned old shader ABI.
Only Apple's host Metal shaders (not game shaders) are regenerated.

The output is a replacement DmIOS executable. A separate, proven IPA repacker
then inserts it while preserving the game Metal image's ZIP compression/CRC.
"""
from __future__ import annotations
import argparse, hashlib, json, os, plistlib, re, shutil, struct, subprocess, sys, time, zipfile
from pathlib import Path

TITLE="0400341027E14000"
PIN="1b7ed33089a2b9ffc6e4829917ce7972be2a0fa4"
BUNDLE="Payload/DmIOS.app/"
BLOCK=16*1024*1024

def fail(msg):
    raise RuntimeError("[SBlade2iOS native relink] "+str(msg))

def cmd(argv,*,cwd=None,env=None,log=None):
    print("+", " ".join(map(str,argv)),flush=True)
    if log:
        with Path(log).open("a") as f:
            r=subprocess.run([str(x) for x in argv],cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT)
        if r.returncode:
            tail=Path(log).read_text(errors="replace")[-5000:]
            fail(f"native build exit {r.returncode}; log: {log}\n{tail}")
    else:
        subprocess.run([str(x) for x in argv],cwd=cwd,env=env,check=True)

def sha256(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for part in iter(lambda:f.read(BLOCK),b""):h.update(part)
    return h.hexdigest()

def extract_member(z,name,path,limit=None):
    info=z.getinfo(name)
    if limit and info.file_size>limit:fail("member too large: "+name)
    path.parent.mkdir(parents=True,exist_ok=True)
    with z.open(info) as inp,path.open("wb") as out:shutil.copyfileobj(inp,out,BLOCK)
    if path.stat().st_size!=info.file_size:fail("incomplete ZIP member: "+name)

def sections_macho(executable):
    """Read thin little-endian arm64 MH_EXECUTE LC_SEGMENT_64 section ranges."""
    secs={}
    with Path(executable).open("rb") as f:
        hdr=f.read(32)
        if len(hdr)!=32:fail("truncated Mach-O")
        magic,cpu,sub,filetype,ncmds,cmdbytes,flags,reserved=struct.unpack("<IiiIIIII",hdr)
        if magic!=0xfeedfacf or cpu!=0x0100000c or filetype!=2:
            fail(f"original binary is not thin arm64 executable ({magic:#x}, {cpu:#x}, {filetype})")
        fsize=Path(executable).stat().st_size
        end=32+cmdbytes
        if ncmds>1000 or cmdbytes>16*1024*1024 or end>fsize:fail("bad Mach-O commands")
        loc=32
        for _ in range(ncmds):
            f.seek(loc)
            desc=f.read(8)
            if len(desc)!=8:fail("truncated Mach-O command")
            command,size=struct.unpack("<II",desc)
            if size<8 or loc+size>end:fail("invalid Mach-O load command size")
            if command==0x19:
                block=desc+f.read(size-8)
                if len(block)<72:fail("truncated LC_SEGMENT_64")
                nsects=struct.unpack_from("<I",block,64)[0]
                if nsects>1000 or 72+80*nsects>len(block):fail("invalid Mach-O section table")
                for i in range(nsects):
                    sect=block[72+80*i:72+80*(i+1)]
                    name,segment,addr,nb,off,align=struct.unpack_from("<16s16sQQII",sect)
                    name=name.rstrip(b"\0").decode("ascii","replace")
                    segment=segment.rstrip(b"\0").decode("ascii","replace")
                    if not nb or off+nb>fsize:continue
                    if (segment,name) in secs:fail("duplicate Mach-O section: "+segment+","+name)
                    secs[(segment,name)]=(off,nb)
            loc+=size
    return secs

def section_sha256(executable, location):
    offset, size = location
    h=hashlib.sha256()
    with Path(executable).open("rb") as f:
        f.seek(offset)
        while size:
            part=f.read(min(size,BLOCK))
            if not part: fail("short section while verifying original guest code")
            h.update(part);size-=len(part)
    return h.hexdigest()

def assert_guest_pages_identical(original_binary,new_binary):
    old=sections_macho(original_binary)
    new=sections_macho(new_binary)
    checked={}
    for n in ("main","subsdk2","sdk"):
        keys=[("__TEXT",f"__dm{n}x0"),(f"__DM{n}W","__img"),("__TEXT",f"__dm{n}x1")]
        if ("__TEXT",f"__dm{n}x2") in old:keys.append(("__TEXT",f"__dm{n}x2"))
        for key in keys:
            if key not in old or key not in new:fail("guest segment disappeared: "+str(key))
            if old[key][1]!=new[key][1]:fail("guest section changed size: "+str(key))
            digest=section_sha256(original_binary,old[key])
            if section_sha256(new_binary,new[key])!=digest:
                fail("original guest ARM64 code/data changed during host relink: "+str(key))
            checked["/".join(key)]={"bytes":old[key][1],"sha256":digest}
    return checked

def extract_guest_sections(old_binary,ipa,z,patch_dir):
    fixups={}
    src_prefix=BUNDLE+"dm/"
    for n in ("main","subsdk2","sdk"):
        member=src_prefix+n+".fixups.tsv"
        if member not in z.namelist():fail("original IPA missing "+member)
        target=patch_dir/(n+".fixups.tsv")
        extract_member(z,member,target,16*1024*1024)
        fixups[n]={}
        for line in target.read_text(errors="replace").splitlines():
            if line.startswith("# ") and len(line.split())>=3:
                fields=line[2:].split(None,1)
                fixups[n][fields[0]]=fields[1].split()[0]
    secs=sections_macho(old_binary)
    manifest={}
    with Path(old_binary).open("rb") as f:
        for n in fixups:
            names=[("__TEXT",f"__dm{n}x0"),(f"__DM{n}W","__img"),("__TEXT",f"__dm{n}x1")]
            if ("__TEXT",f"__dm{n}x2") in secs:names.append(("__TEXT",f"__dm{n}x2"))
            if any(x not in secs for x in names):fail(f"missing original guest embedded sections for {n}: "+repr([x for x in names if x not in secs]))
            result=patch_dir/(n+".patched.bin")
            total=0; sizes=[]
            with result.open("wb") as out:
                for segment in names:
                    off,size=secs[segment]
                    f.seek(off)
                    left=size
                    while left:
                        part=f.read(min(left,BLOCK))
                        if not part:fail("short Mach-O section for "+n)
                        out.write(part);left-=len(part)
                    sizes.append(size);total+=size
            if total<0x4000 or total>1_500_000_000:fail("reconstructed guest module size suspicious: "+n)
            hdr=fixups[n]
            for req in ("TEXT_END","PATCH_OFF","KEY_PAGE_OFF","KEY_PAGE_SIZE"):
                if req not in hdr:fail("missing guest fixup header: "+n+" "+req)
            text_end=int(hdr["TEXT_END"],16)
            if sizes[0]!=(text_end+0x3fff)&~0x3fff:
                fail(f"rewritten module {n} text section differs from original fixups")
            if total%0x4000:fail("misaligned guest module "+n)
            manifest[n]={"total_bytes":total,"section_bytes":sizes,"sha256":sha256(result)}
    # Other original rewrite tables are used *unaltered* by the runtime.
    for info in z.infolist():
        if not info.filename.startswith(src_prefix) or info.is_dir():continue
        rel=info.filename[len(src_prefix):]
        if "/" in rel or not rel.endswith((".fixups.tsv",".gates.tsv",".cuts.tsv",".obs.tsv",".tsv")):continue
        target=patch_dir/rel
        if not target.exists():extract_member(z,info.filename,target,256*1024*1024)
    return manifest

def generate_and_build(engine,work,patch_dir,original_app_plist,original_binary):
    ios=engine/"dm/ios"
    gen=ios/"Gen"
    if gen.exists():shutil.rmtree(gen)
    gen.mkdir();(gen/"dm").mkdir()
    env=dict(os.environ)
    env.update(GAME=TITLE,DM_BUNDLE_ID="org.nxnative."+TITLE.lower(),
               DM_DISPLAY_NAME=str(original_app_plist.get("CFBundleDisplayName","Stellar Blade")),
               DM_APP_VERSION=str(original_app_plist.get("CFBundleShortVersionString","1.0")),
               DM_APP_CATEGORY="public.app-category.action-games",DM_TEAM_ID="0000000000",
               DM_LANG=str(original_app_plist.get("DMLanguage","en-US")),DM_SHOW_FPS="YES",
               DM_SCHEME_NAME="DmIOS",GFXAPI="nvn")
    xconfig=subprocess.run([sys.executable,"tools/gen_build.py",engine/"dm/host",gen],
                            cwd=ios,env=env,capture_output=True,text=True)
    if xconfig.returncode:fail("native host generation failed: "+(xconfig.stdout+xconfig.stderr)[-4500:])
    embed=subprocess.run([sys.executable,"tools/gen_embed.py",patch_dir,gen/"embed.S","main","subsdk2","sdk"],
                         cwd=ios,env=env,capture_output=True,text=True)
    if embed.returncode:fail("embedded original guest pages failed: "+embed.stderr[-4500:])
    xconfig_text=xconfig.stdout
    if "HEADER_SEARCH_PATHS" not in xconfig_text or "DM_FRAMEWORKS" not in xconfig_text:
        fail("native host source/SDK generation is incomplete")
    outroot=(work/"XcodeDerived").resolve()
    xconfig_text+="\nOTHER_LDFLAGS = $(inherited) $(DM_FRAMEWORKS) "+embed.stdout.strip()+"\n"
    xconfig_text+="DM_XCODE_OUTPUT_ROOT = "+str(outroot)+"\n"
    (gen/"dm.xcconfig").write_text(xconfig_text,encoding="utf-8")
    # Restore original tables and the exact launcher from original IPA in Gen/dm.
    for p in (work/"original_dm").rglob("*"):
        if p.is_file():
            dest=gen/"dm"/p.relative_to(work/"original_dm")
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,dest)
    (gen/"Assets.xcassets").mkdir()
    (gen/"Assets.xcassets"/"Contents.json").write_text('{"info":{"author":"xcode","version":1}}\n')
    (gen/"Info.plist").write_bytes(plistlib.dumps(original_app_plist))
    cmd(["xcodegen","generate","-q"],cwd=ios,env=env)
    logfile=(work/"native-xcodebuild.log").resolve()
    cmd(["xcodebuild","-project","DmIOS.xcodeproj","-scheme","DmIOS","-configuration","Release",
         "-destination","generic/platform=iOS","-derivedDataPath",outroot,
         "CODE_SIGNING_ALLOWED=NO","CODE_SIGNING_REQUIRED=NO","CODE_SIGN_IDENTITY=",
         "DM_COPY_GAME_RESOURCES=NO",f"DM_XCODE_OUTPUT_ROOT={outroot}",
         f"SYMROOT={outroot}/Build/Products",f"OBJROOT={outroot}/Build/Intermediates.noindex","build"],
        cwd=ios,env=env,log=logfile)
    product=outroot/"Build/Products/Release-iphoneos/DmIOS.app/DmIOS"
    if not product.is_file() or product.stat().st_size<10*1024*1024:fail("missing/empty native host build binary")
    sec=sections_macho(product)
    for n in ("main","subsdk2","sdk"):
        if ("__TEXT",f"__dm{n}x0") not in sec:fail("new binary lost original guest code: "+n)
    checked=assert_guest_pages_identical(original_binary,product)
    target=work/"DmIOS-relinked"
    shutil.copy2(product,target)
    target.chmod(target.stat().st_mode|0o111)
    return target,logfile,checked

UPSTREAM_PATCHES = json.loads("[{\"path\":\"dm/gfx/nvn/nvn_mtl.m\",\"hunks\":[{\"old\":\"        have = nil;\\n    }\\n    alias_key ak = tex_alias_key(t);\\n    if (!have) have = own_alias_take(t->serial, &ak);   // found and published in one hold (nvn_owner.m)\\n    if (have && !off && t->pool && nvn_sparse_pool(t->pool) && obj_is_tex(have)) {\\n        id<MTLTexture> cur = (id<MTLTexture>)have, root = cur;\\n        while (root.parentTexture) root = root.parentTexture;\",\"new\":\"        have = nil;\\n    }\\n    alias_key ak = tex_alias_key(t);\\n    if (!have) have = (retired && t->d.target == NVN_TEXTURE_TARGET_BUFFER) ? own_alias_take_retired(&ak) : own_alias_take(t->serial, &ak);   // retired buffer textures stay in g_alias without crowding g_ghost\\n    if (have && !off && t->pool && nvn_sparse_pool(t->pool) && obj_is_tex(have)) {\\n        id<MTLTexture> cur = (id<MTLTexture>)have, root = cur;\\n        while (root.parentTexture) root = root.parentTexture;\"},{\"old\":\"        if (!mt) return NULL;\\n        tex_meta_set(mt, t, TEX_META_BUFFER, 0);\\n        res_add(mt);\\n        id<MTLTexture> got = own_alias_publish(t->serial, &ak, mt);\\n        if (got != mt) defer_obj_release(mt);   // another thread registered one over the same storage meanwhile: that one is shared\\n        return tex_mtl_result(got, owned);\\n    }\",\"new\":\"        if (!mt) return NULL;\\n        tex_meta_set(mt, t, TEX_META_BUFFER, 0);\\n        res_add(mt);\\n        id<MTLTexture> got = retired ? own_alias_publish_retired(&ak, mt) : own_alias_publish(t->serial, &ak, mt);\\n        if (got != mt) defer_obj_release(mt);   // another thread registered one over the same storage meanwhile: that one is shared\\n        return tex_mtl_result(got, owned);\\n    }\"},{\"old\":\"\\n// ---------- Descriptor pool: texture ID / sampler ID → object ----------\\n// At registration the whole texture object is snapshotted (NVN semantics: the descriptor has been written into the pool); view: the MTLTexture for that ID (a view or the base texture, held via CFBridgingRetain) and the serial-table / guest-write generations at the time it was obtained\\ntypedef struct { tex_t t; int ok; view_t v; int has_v; void *view, *view_fam; uint64_t view_id, view_rid, view_fam_wh, view_ser, view_dirty, view_stamp; const void *view_span; int view_pkg; uint32_t view_pf; uint8_t view_tt, view_nl;   // view_pkg: CPU-written (packaged); only those depend on guest writes (view_dirty); view_pf / view_tt / view_nl / view_fam / view_fam_wh: immutable pixelFormat / textureType / mipmapLevelCount / compressed NvImageHeap owner (retained via view) and effective geometry of view\\n                 void *palt[5], *palt_of[5]; uint64_t palt_rid[5];   // Four layered views (pool_lk) and the sampled buffer's float view. Pool snapshots can keep all of them at once.\\n                 void *alt, *alt_of; uint64_t alt_rid; uint8_t alt_type;   // alt: compatible view used when the shader's declared type differs from view (tex_fit), alt_of = the view it was built from\\n                 void *im, *im_of; uint64_t im_rid;                       // im: the view an image slot reads in the shader's pixel class (img_fit), im_of = the view it was built from\",\"new\":\"\\n// ---------- Descriptor pool: texture ID / sampler ID → object ----------\\n// At registration the whole texture object is snapshotted (NVN semantics: the descriptor has been written into the pool); view: the MTLTexture for that ID (a view or the base texture, held via CFBridgingRetain) and the serial-table / guest-write generations at the time it was obtained\\ntypedef struct { tex_t t; int ok; view_t v; int has_v; void *view, *view_fam, *view_tbuf_root; uint64_t view_id, view_rid, view_fam_wh, view_ser, view_dirty, view_stamp; const void *view_span; int view_pkg; uint32_t view_pf; uint8_t view_tt, view_nl;   // view_pkg: CPU-written (packaged); only those depend on guest writes (view_dirty); view_pf / view_tt / view_nl / view_fam / view_fam_wh: immutable pixelFormat / textureType / mipmapLevelCount / compressed NvImageHeap owner (retained via view) and effective geometry of view; view_tbuf_root: root MTLTexture counted in own_treg_hold for NVN_TEXTURE_TARGET_BUFFER\\n                 void *palt[5], *palt_of[5]; uint64_t palt_rid[5];   // Four layered views (pool_lk) and the sampled buffer's float view. Pool snapshots can keep all of them at once.\\n                 void *alt, *alt_of; uint64_t alt_rid; uint8_t alt_type;   // alt: compatible view used when the shader's declared type differs from view (tex_fit), alt_of = the view it was built from\\n                 void *im, *im_of; uint64_t im_rid;                       // im: the view an image slot reads in the shader's pixel class (img_fit), im_of = the view it was built from\"},{\"old\":\"// so a linear texture built directly on a pool kept the whole pool buffer alive (6 to 17 finalized 16 MB pool buffers stayed alive in Engage's title demo). If the ID is still used, the next lookup rebuilds it on the slow path\\nstatic void treg_drop_im(treg_t *r) { if (r->im) { defer_obj_unref((__bridge id)r->im); CFRelease(r->im); r->im = r->im_of = NULL; r->im_rid = 0; } }   // the image class view (img_fit)\\nstatic void treg_drop_views(treg_t *r) {\\n    if (r->view) { defer_obj_unref((__bridge id)r->view); CFRelease(r->view); r->view = NULL; r->view_fam = NULL; r->view_id = r->view_rid = r->view_fam_wh = 0; r->view_pf = 0; r->view_tt = 0; r->view_nl = 0; }\\n    if (r->alt) { defer_obj_unref((__bridge id)r->alt); CFRelease(r->alt); r->alt = r->alt_of = NULL; r->alt_rid = 0; }\\n    for (unsigned k = 0; k < sizeof r->palt / sizeof r->palt[0]; k++) if (r->palt[k]) { defer_obj_unref((__bridge id)r->palt[k]); CFRelease(r->palt[k]); r->palt[k] = r->palt_of[k] = NULL; r->palt_rid[k] = 0; }\",\"new\":\"// so a linear texture built directly on a pool kept the whole pool buffer alive (6 to 17 finalized 16 MB pool buffers stayed alive in Engage's title demo). If the ID is still used, the next lookup rebuilds it on the slow path\\nstatic void treg_drop_im(treg_t *r) { if (r->im) { defer_obj_unref((__bridge id)r->im); CFRelease(r->im); r->im = r->im_of = NULL; r->im_rid = 0; } }   // the image class view (img_fit)\\nstatic void treg_drop_views(treg_t *r) {\\n    if (r->view_tbuf_root) { own_treg_hold(r->view_tbuf_root, -1); r->view_tbuf_root = NULL; }\\n    if (r->view) { defer_obj_unref((__bridge id)r->view); CFRelease(r->view); r->view = NULL; r->view_fam = NULL; r->view_id = r->view_rid = r->view_fam_wh = 0; r->view_pf = 0; r->view_tt = 0; r->view_nl = 0; }\\n    if (r->alt) { defer_obj_unref((__bridge id)r->alt); CFRelease(r->alt); r->alt = r->alt_of = NULL; r->alt_rid = 0; }\\n    for (unsigned k = 0; k < sizeof r->palt / sizeof r->palt[0]; k++) if (r->palt[k]) { defer_obj_unref((__bridge id)r->palt[k]); CFRelease(r->palt[k]); r->palt[k] = r->palt_of[k] = NULL; r->palt_rid[k] = 0; }\"},{\"old\":\"    }\\n    return need_sw;\\n}\\n// Caller holds g_rmu through the handoff. The registration owns every non-null result in rp->view.\\n#define tex_by_id(tid) ((__bridge id<MTLTexture>)tex_by_id_ref(tid))\\nstatic void *tex_by_id_ref(int tid) {\",\"new\":\"    }\\n    return need_sw;\\n}\\nstatic int alias_shared(const tex_t *t);\\n// Caller holds g_rmu through the handoff. The registration owns every non-null result in rp->view.\\n#define tex_by_id(tid) ((__bridge id<MTLTexture>)tex_by_id_ref(tid))\\nstatic void *tex_by_id_ref(int tid) {\"},{\"old\":\"        // used to keep the cached texture and mark it valid again, and the fast paths (tex_fast_rid) gave the pool tables its resource ID after the host had released it and dropped\\n        // its residency: GPU page faults in the shaders that sample it (docs/reference/rendering.md, \\\"A texture ID with no texture kept its cached view\\\")\\n        if (base && (base == v || v.parentTexture == base)) { rp->view_ser = sg; rp->view_dirty = dg; treg_pkg_stamp(rp, base); return rp->view; }\\n        defer_obj_unref(v); CFRelease(rp->view); rp->view = NULL; rp->view_fam = NULL; rp->view_rid = rp->view_fam_wh = 0; rp->view_pf = 0; rp->view_tt = 0; rp->view_nl = 0; v = nil;\\n    } else base = treg_tex(rp);\\n    rp->view_pkg = !rp->gone && tex_from_storage(&rp->t);   // the first resolution can discover CPU-written storage\",\"new\":\"        // used to keep the cached texture and mark it valid again, and the fast paths (tex_fast_rid) gave the pool tables its resource ID after the host had released it and dropped\\n        // its residency: GPU page faults in the shaders that sample it (docs/reference/rendering.md, \\\"A texture ID with no texture kept its cached view\\\")\\n        if (base && (base == v || v.parentTexture == base)) { rp->view_ser = sg; rp->view_dirty = dg; treg_pkg_stamp(rp, base); return rp->view; }\\n        if (rp->view_tbuf_root) { own_treg_hold(rp->view_tbuf_root, -1); rp->view_tbuf_root = NULL; }\\n        defer_obj_unref(v); CFRelease(rp->view); rp->view = NULL; rp->view_fam = NULL; rp->view_rid = rp->view_fam_wh = 0; rp->view_pf = 0; rp->view_tt = 0; rp->view_nl = 0; v = nil;\\n    } else base = treg_tex(rp);\\n    rp->view_pkg = !rp->gone && tex_from_storage(&rp->t);   // the first resolution can discover CPU-written storage\"},{\"old\":\"            }\\n            g_treg_transient[g_ntreg_transient++] = tid; rp->in_transient = 1;\\n        }\\n        if (!own_peek_ref(rp->t.serial)) { rp->transient_sub = g_sub_serial; g_treg_sub_transient_any = 1; }\\n        else rp->transient_sub = 0;\\n    }\\n    rp->view = (void *)CFBridgingRetain(v); rp->view_rid = v.gpuResourceID._impl; rp->view_tt = (uint8_t)v.textureType; rp->view_nl = (uint8_t)v.mipmapLevelCount; rp->view_pf = (uint32_t)v.pixelFormat;\\n    { uint64_t fwh = 0; NvImageHeap *fo = fam_owner(v, &fwh); rp->view_fam = (fo && fo->compressed) ? (__bridge void *)fo : NULL; rp->view_fam_wh = rp->view_fam ? fwh : 0; }\\n    rp->view_ser = sg; rp->view_dirty = dg; treg_pkg_stamp(rp, base);\\n    if (rp->stand) { treg_drop_stand(rp); g_stand_done++; }   // the tables take the ID again (own_note), or are updated by pool_seen_scan\",\"new\":\"            }\\n            g_treg_transient[g_ntreg_transient++] = tid; rp->in_transient = 1;\\n        }\\n        if (!own_peek_ref(rp->t.serial) && !(rp->t.d.target == NVN_TEXTURE_TARGET_BUFFER && alias_shared(&rp->t))) { rp->transient_sub = g_sub_serial; g_treg_sub_transient_any = 1; }\\n        else rp->transient_sub = 0;\\n    }\\n    rp->view = (void *)CFBridgingRetain(v); rp->view_rid = v.gpuResourceID._impl; rp->view_tt = (uint8_t)v.textureType; rp->view_nl = (uint8_t)v.mipmapLevelCount; rp->view_pf = (uint32_t)v.pixelFormat;\\n    if (rp->t.d.target == NVN_TEXTURE_TARGET_BUFFER) {\\n        id<MTLTexture> rt_ = v;\\n        while (rt_.parentTexture) rt_ = rt_.parentTexture;\\n        rp->view_tbuf_root = (__bridge void *)rt_;\\n        own_treg_hold(rp->view_tbuf_root, 1);\\n    }\\n    { uint64_t fwh = 0; NvImageHeap *fo = fam_owner(v, &fwh); rp->view_fam = (fo && fo->compressed) ? (__bridge void *)fo : NULL; rp->view_fam_wh = rp->view_fam ? fwh : 0; }\\n    rp->view_ser = sg; rp->view_dirty = dg; treg_pkg_stamp(rp, base);\\n    if (rp->stand) { treg_drop_stand(rp); g_stand_done++; }   // the tables take the ID again (own_note), or are updated by pool_seen_scan\"},{\"old\":\"            int ret_trans = g_treg[id_].retired && g_treg[id_].view != NULL;\\n            for (int k = 0; k < POOL_SNAPS; k++) { pool_snap *q = &g_psnap[k]; int at = id_ - q->base;\\n                if (!q->buf || q->samp || at < 0 || (uint32_t)at >= *(uint32_t *)q->buf.contents) continue;\\n                if (q->dtt == MTLTextureTypeTextureBuffer) { q->reg = 0; continue; }\\n                uint64_t er = tr;\\n                if ((MTLTextureType)q->dtt != tt) {   // a table of another type: a view when a shader read the ID through its type (pool_fit)\\n                    if (!pool_seen_t(id_, q->dtt)) continue;\\n                    er = pool_bridge_pair((int)tt, q->dtt) ? pool_fit(id_, (__bridge id<MTLTexture>)tv, q->dtt) : 0;\\n                    if (!er) { pool_type_note(id_, (int)tt, q->dtt); continue; } }\\n                pool_snap_set(q, (uint32_t)at, er, &forked);\\n                treg_sampled_pkg_add(id_);\\n                if (ret_trans) { ids_push(&q->trans, id_); if (!q->trans_gen) q->trans_gen = g_treg_trans_gen; if (sub_trans && !q->sub) q->sub = g_sub_serial; } }\",\"new\":\"            int ret_trans = g_treg[id_].retired && g_treg[id_].view != NULL;\\n            for (int k = 0; k < POOL_SNAPS; k++) { pool_snap *q = &g_psnap[k]; int at = id_ - q->base;\\n                if (!q->buf || q->samp || at < 0 || (uint32_t)at >= *(uint32_t *)q->buf.contents) continue;\\n                uint64_t er = tr;\\n                if ((MTLTextureType)q->dtt != tt) {   // a table of another type: a view when a shader read the ID through its type (pool_fit)\\n                    if (q->dtt == MTLTextureTypeTextureBuffer || !pool_seen_t(id_, q->dtt)) continue;\\n                    er = pool_bridge_pair((int)tt, q->dtt) ? pool_fit(id_, (__bridge id<MTLTexture>)tv, q->dtt) : 0;\\n                    if (!er) { pool_type_note(id_, (int)tt, q->dtt); continue; } }\\n                if (q->dtt == MTLTextureTypeTextureBuffer) { q->reg = 0; continue; }\\n                pool_snap_set(q, (uint32_t)at, er, &forked);\\n                treg_sampled_pkg_add(id_);\\n                if (ret_trans) { ids_push(&q->trans, id_); if (!q->trans_gen) q->trans_gen = g_treg_trans_gen; if (sub_trans && !q->sub) q->sub = g_sub_serial; } }\"},{\"old\":\"    // one is copied and patched, as draws already encoded read the old one. A sparse mapping comes as notes of the textures it changes (treg_sparse_notes). Ocarina of Time,\\n    // a seven-minute walk through Kokiri Forest: building the tables whole took about 53 s (61,000 builds)\\n    int nn = (samp ? g_nsreg : g_ntreg) - base; if (nn < 1) nn = 1;\\n    if (p && !walk_on && (samp || dtt != MTLTextureTypeTextureBuffer)) do {\\n        if (rg - p->reg >= REG_LOG || sg - p->ser >= SER_LOG) { g_stat_pool_nopatch[0]++; break; }\\n        if (*(const uint32_t *)p->buf.contents != (uint32_t)nn) { g_stat_pool_nopatch[2]++; break; }\\n        static int *ids; static size_t idcap; size_t nid = 0; int known = 1, pools = 0;\",\"new\":\"    // one is copied and patched, as draws already encoded read the old one. A sparse mapping comes as notes of the textures it changes (treg_sparse_notes). Ocarina of Time,\\n    // a seven-minute walk through Kokiri Forest: building the tables whole took about 53 s (61,000 builds)\\n    int nn = (samp ? g_nsreg : g_ntreg) - base; if (nn < 1) nn = 1;\\n    if (p && !walk_on) do {\\n        if (rg - p->reg >= REG_LOG || sg - p->ser >= SER_LOG) { g_stat_pool_nopatch[0]++; break; }\\n        if (*(const uint32_t *)p->buf.contents != (uint32_t)nn) { g_stat_pool_nopatch[2]++; break; }\\n        static int *ids; static size_t idcap; size_t nid = 0; int known = 1, pools = 0;\"},{\"old\":\"        #undef POOL_ID\\n        if (!known) { g_stat_pool_nopatch[3]++; break; }\\n        if (nid >= POOL_IDS_MAX) { g_stat_pool_nopatch[0]++; break; }\\n        uint64_t *e = (uint64_t *)((uint8_t *)p->buf.contents + DMSH_POOL_HEAD), dummy = e[nn], room = samp ? UINT64_MAX : pool_room(), spent = g_walk_spent;\\n        int gone = 0, left = 0, left_req = 0, alloc_failed = 0; id<MTLBuffer> b = nil; uint64_t *be = NULL, lpos = 0;   // lpos: the log position the old buffer holds, where this patch's entries begin\\n        pool_ids nd = {0}, nt = {0}; ids_begin(0); ids_begin(1);\\n        if (!pools) ids_keep(0, &nd, &p->dead);    // not taken again: they stay on the list for the next pool change\\n        if (!stale) {\",\"new\":\"        #undef POOL_ID\\n        if (!known) { g_stat_pool_nopatch[3]++; break; }\\n        if (nid >= POOL_IDS_MAX) { g_stat_pool_nopatch[0]++; break; }\\n        int is_tbuf = !samp && dtt == MTLTextureTypeTextureBuffer;\\n        size_t lead_off = DMSH_POOL_HEAD + 8 * (size_t)(nn + 1);\\n        size_t bytes = lead_off + (is_tbuf ? 4 * (size_t)(nn + 1) : 0);\\n        uint64_t *e = (uint64_t *)((uint8_t *)p->buf.contents + DMSH_POOL_HEAD), dummy = e[nn], room = samp ? UINT64_MAX : pool_room(), spent = g_walk_spent;\\n        const uint32_t *old_leads = is_tbuf ? (const uint32_t *)(const void *)((const uint8_t *)p->buf.contents + lead_off) : NULL;\\n        int gone = 0, left = 0, left_req = 0, alloc_failed = 0; id<MTLBuffer> b = nil; uint64_t *be = NULL, lpos = 0; uint32_t *bleads = NULL;   // lpos: the log position the old buffer holds, where this patch's entries begin\\n        pool_ids nd = {0}, nt = {0}; ids_begin(0); ids_begin(1);\\n        if (!pools) ids_keep(0, &nd, &p->dead);    // not taken again: they stay on the list for the next pool change\\n        if (!stale) {\"},{\"old\":\"        for (size_t k = 0; k < nid; k++) {\\n            int i = ids[k] - base; if (i < 0 || i >= nn || (samp && !i)) continue;\\n            uint64_t used = g_walk_spent - spent, limit = used < room ? room - used : 0;   // what this patch made comes off the room\\n            int d = 0, t = 0; uint64_t r = pool_entry(samp, dtt, dpf, ids[k], limit, &gone, &left, &left_req, &t, &d, NULL); r = r ? r : dummy;\\n            if (d) ids_add(0, &nd, ids[k]);\\n            if (t) { ids_add(1, &nt, ids[k]); if (t == 1) has_sub_trans = 1; }\\n            if (r == (be ? be[i] : e[i])) continue;\\n            if (!b) {\\n                b = pool_patch_take(p);\\n                if (!b) { alloc_failed = 1; g_stat_pool_nopatch[5]++; break; }\\n                be = (uint64_t *)((uint8_t *)b.contents + DMSH_POOL_HEAD); lpos = g_plog[p - g_psnap].n;\\n            }\\n            be[i] = r; plog_add(p, (uint32_t)i, r);\\n        }\\n        if (alloc_failed) { free(nd.v); free(nt.v); break; }   // leave the snapshot and its lists untouched for the rebuild path below\\n        g_stat_pool_pchg += pools; g_stat_pool_schg += stale; free(p->dead.v); free(p->trans.v);\\n        p->reg = rg; p->ser = sg; p->sub = has_sub_trans ? g_sub_serial : 0; p->trans_gen = nt.n ? g_treg_trans_gen : 0; p->sync_sub = g_sub_serial; p->dead = nd; p->trans = nt;\\n        if (left) { p->left += left; p->left_req += left_req; p->frame = atomic_load(&g_cur_frame); }   // textures past this frame's room: the walk goes on next frame, as for its own\\n        if (!b) { g_stat_pool_kept++; *out = p->buf; return p->gpu; }\\n        pool_table_give(p->buf, (int)(p - g_psnap), lpos); p->buf = b; p->gpu = b.gpuAddress;\\n        g_psnap_gen++; g_stat_pool_patched++;\\n        *out = b; return p->gpu;\\n    } while (0);\",\"new\":\"        for (size_t k = 0; k < nid; k++) {\\n            int i = ids[k] - base; if (i < 0 || i >= nn || (samp && !i)) continue;\\n            uint64_t used = g_walk_spent - spent, limit = used < room ? room - used : 0;   // what this patch made comes off the room\\n            int d = 0, t = 0; uint32_t lead = 0xffffffffu;\\n            uint64_t r = pool_entry(samp, dtt, dpf, ids[k], limit, &gone, &left, &left_req, &t, &d, is_tbuf ? &lead : NULL);\\n            if (!r) lead = 0xffffffffu;\\n            r = r ? r : dummy;\\n            if (d) ids_add(0, &nd, ids[k]);\\n            if (t) { ids_add(1, &nt, ids[k]); if (t == 1) has_sub_trans = 1; }\\n            int chg = (r != (be ? be[i] : e[i])) || (is_tbuf && lead != (bleads ? bleads[i] : old_leads[i]));\\n            if (!chg) continue;\\n            if (!b) {\\n                if (is_tbuf) {\\n                    b = pool_table_take(bytes);\\n                    if (!b) { alloc_failed = 1; g_stat_pool_nopatch[5]++; break; }\\n                    memcpy(b.contents, p->buf.contents, bytes);\\n                    be = (uint64_t *)((uint8_t *)b.contents + DMSH_POOL_HEAD);\\n                    bleads = (uint32_t *)(void *)((uint8_t *)b.contents + lead_off);\\n                } else {\\n                    b = pool_patch_take(p);\\n                    if (!b) { alloc_failed = 1; g_stat_pool_nopatch[5]++; break; }\\n                    be = (uint64_t *)((uint8_t *)b.contents + DMSH_POOL_HEAD); lpos = g_plog[p - g_psnap].n;\\n                }\\n            }\\n            be[i] = r;\\n            if (bleads) bleads[i] = lead;\\n            else plog_add(p, (uint32_t)i, r);\\n        }\\n        if (alloc_failed) { free(nd.v); free(nt.v); break; }   // leave the snapshot and its lists untouched for the rebuild path below\\n        g_stat_pool_pchg += pools; g_stat_pool_schg += stale; free(p->dead.v); free(p->trans.v);\\n        p->reg = rg; p->ser = sg; p->sub = has_sub_trans ? g_sub_serial : 0; p->trans_gen = nt.n ? g_treg_trans_gen : 0; p->sync_sub = g_sub_serial; p->dead = nd; p->trans = nt;\\n        if (left) { p->left += left; p->left_req += left_req; p->frame = atomic_load(&g_cur_frame); }   // textures past this frame's room: the walk goes on next frame, as for its own\\n        if (!b) { g_stat_pool_kept++; *out = p->buf; return p->gpu; }\\n        pool_table_give(p->buf, is_tbuf ? -1 : (int)(p - g_psnap), is_tbuf ? 0 : lpos); p->buf = b; p->gpu = b.gpuAddress;\\n        g_psnap_gen++; g_stat_pool_patched++;\\n        *out = b; return p->gpu;\\n    } while (0);\"},{\"old\":\"    // provided it was already validated in this submission (so anything retired since waits behind this submission's fence) or nothing has changed since it was built. A table from an earlier\\n    // submission with unapplied changes does not stand: textures or views retired in earlier submissions may already have left the residency set.\\n    if (g_walk_sub != g_sub_serial) { g_walk_sub = g_sub_serial; g_walk_ms = 0; }\\n    if (p && p->buf && g_walk_ms >= POOL_SUB_MS && !stale && (p->sync_sub == g_sub_serial || (p->reg == rg && p->ser == sg)) && (samp || dtt != MTLTextureTypeTextureBuffer)) { p->sync_sub = g_sub_serial; *out = p->buf; return p->gpu; }\\n    pool_snap *was = p;\\n    uint64_t t0 = mach_absolute_time();\\n    int n = (samp ? g_nsreg : g_ntreg) - base; if (n < 1) n = 1;\",\"new\":\"    // provided it was already validated in this submission (so anything retired since waits behind this submission's fence) or nothing has changed since it was built. A table from an earlier\\n    // submission with unapplied changes does not stand: textures or views retired in earlier submissions may already have left the residency set.\\n    if (g_walk_sub != g_sub_serial) { g_walk_sub = g_sub_serial; g_walk_ms = 0; }\\n    if (p && p->buf && (samp || dtt != MTLTextureTypeTextureBuffer) && g_walk_ms >= POOL_SUB_MS && !stale && (p->sync_sub == g_sub_serial || (p->reg == rg && p->ser == sg))) { p->sync_sub = g_sub_serial; *out = p->buf; return p->gpu; }\\n    pool_snap *was = p;\\n    uint64_t t0 = mach_absolute_time();\\n    int n = (samp ? g_nsreg : g_ntreg) - base; if (n < 1) n = 1;\"},{\"old\":\"        (bindless_pool && (!(g_treg[tid].t.d.flags & NVN_TEXTURE_FLAGS_IMAGE) || !img_pool_matches(&g_treg[tid], b)))) { os_unfair_lock_unlock(&g_rmu); return; }\\n    tex_t image = g_treg[tid].t; image.d.flags |= NVN_TEXTURE_FLAGS_IMAGE; mtl_tex_gpu_written(&image);\\n    unsigned level = g_treg[tid].has_v && g_treg[tid].v.set_levels ? g_treg[tid].v.base_level : 0;\\n    id<MTLTexture> base = tex_mtl_replay(&image); sparse_gpu_wrote(&image); tu_wrote(base); while (base.parentTexture) base = base.parentTexture;\\n    int reinterpret = b->atom == 1 && b->dpf != NVN_DPF_FLOAT && tex_atomic_alias(base);\\n    int upgrade = base && (!(base.usage & MTLTextureUsageShaderWrite) || reinterpret);\\n    os_unfair_lock_unlock(&g_rmu);\",\"new\":\"        (bindless_pool && (!(g_treg[tid].t.d.flags & NVN_TEXTURE_FLAGS_IMAGE) || !img_pool_matches(&g_treg[tid], b)))) { os_unfair_lock_unlock(&g_rmu); return; }\\n    tex_t image = g_treg[tid].t; image.d.flags |= NVN_TEXTURE_FLAGS_IMAGE; mtl_tex_gpu_written(&image);\\n    unsigned level = g_treg[tid].has_v && g_treg[tid].v.set_levels ? g_treg[tid].v.base_level : 0;\\n    int retired = g_treg[tid].retired;\\n    id<MTLTexture> base = (__bridge id<MTLTexture>)tex_mtl_resolve(&image, NULL, retired, NULL); sparse_gpu_wrote(&image); tu_wrote(base); while (base.parentTexture) base = base.parentTexture;\\n    int reinterpret = b->atom == 1 && b->dpf != NVN_DPF_FLOAT && tex_atomic_alias(base);\\n    int upgrade = base && (!(base.usage & MTLTextureUsageShaderWrite) || reinterpret);\\n    os_unfair_lock_unlock(&g_rmu);\"},{\"old\":\"                const treg_t *r = &g_treg[tid];\\n                // A GPU-selected ordinary descriptor already has the usage its format allows. The ID alone cannot mark its guest storage GPU-written.\\n                if (!r->ok || r->gone || !(r->t.d.flags & NVN_TEXTURE_FLAGS_IMAGE) || !img_pool_matches(r, b)) continue;\\n                if (nprep == prep_cap) { prep_cap = prep_cap ? prep_cap * 2 : 64; prep_ids = realloc_or_die(prep_ids, (size_t)prep_cap * sizeof *prep_ids, \\\"image pool prepare\\\"); }\\n                prep_ids[nprep++] = tid;\\n                if (bcp_kind(&r->t)) {\",\"new\":\"                const treg_t *r = &g_treg[tid];\\n                // A GPU-selected ordinary descriptor already has the usage its format allows. The ID alone cannot mark its guest storage GPU-written.\\n                if (!r->ok || r->gone || !(r->t.d.flags & NVN_TEXTURE_FLAGS_IMAGE) || !img_pool_matches(r, b)) continue;\\n                // Buffer textures already get full ShaderWrite/ShaderAtomic usage at creation (tbuf_usage) and never use compressed image heaps,\\n                // compressed-alias pairs, or atomic format aliasing; skip eager materialization (which also crowds g_ghost for retired descriptors).\\n                if (r->t.d.target == NVN_TEXTURE_TARGET_BUFFER) { mtl_tex_gpu_written(&r->t); continue; }\\n                if (nprep == prep_cap) { prep_cap = prep_cap ? prep_cap * 2 : 64; prep_ids = realloc_or_die(prep_ids, (size_t)prep_cap * sizeof *prep_ids, \\\"image pool prepare\\\"); }\\n                prep_ids[nprep++] = tid;\\n                if (bcp_kind(&r->t)) {\"}]},{\"path\":\"dm/gfx/nvn/nvn_owner.h\",\"hunks\":[{\"old\":\"id own_alias_publish(uint64_t serial, const alias_key *k, id o);        // registration: o takes k's bytes over (the entries of the pool it overlaps under another description go, unless a\\n                                                                        // live entry or a pin holds them or a lookup found them lately), goes in under k and is published under serial.\\n                                                                        // → what serial resolves to now: o, or the texture another thread registered under k first (o is then the caller's to retire)\\nid own_alias_peek(const alias_key *k);                                  // k's shared texture (not marked looked up)\\nint own_alias_has_any(const alias_key *k, const uint8_t *twins);        // whether k or any of its sRGB/linear twin formats (up to 4, zero-terminated) has a shared texture\\nint own_alias_overlaps(const alias_key *k);                             // whether another description in the sharing table overlaps k's byte range in k->pool (uses g_alias_cells)\",\"new\":\"id own_alias_publish(uint64_t serial, const alias_key *k, id o);        // registration: o takes k's bytes over (the entries of the pool it overlaps under another description go, unless a\\n                                                                        // live entry or a pin holds them or a lookup found them lately), goes in under k and is published under serial.\\n                                                                        // → what serial resolves to now: o, or the texture another thread registered under k first (o is then the caller's to retire)\\nid own_alias_take_retired(const alias_key *k);                          // k's shared texture, marked looked up without a g_ghost entry (retired buffer textures live in g_alias alone)\\nid own_alias_publish_retired(const alias_key *k, id o);                 // same as own_alias_publish without a g_ghost entry (retired buffer textures live in g_alias alone)\\nvoid own_treg_hold(const void *obj, int delta);                         // refcount of active g_treg buffer-texture roots (leaf lock, safe under g_rmu)\\nid own_alias_peek(const alias_key *k);                                  // k's shared texture (not marked looked up)\\nint own_alias_has_any(const alias_key *k, const uint8_t *twins);        // whether k or any of its sRGB/linear twin formats (up to 4, zero-terminated) has a shared texture\\nint own_alias_overlaps(const alias_key *k);                             // whether another description in the sharing table overlaps k's byte range in k->pool (uses g_alias_cells)\"}]},{\"path\":\"dm/gfx/nvn/nvn_owner.m\",\"hunks\":[{\"old\":\"typedef struct { unsigned refs; void *object; } tex_pin;\\nstatic nvn_hmap g_tex_pins = {.klen = 8}, g_tex_pin_objects = {.klen = sizeof(uintptr_t)};\\n\\nint serial_table_holds(const void *o) { uintptr_t k = (uintptr_t)o; return nvn_hm_get(&g_by_serial_held, &k) != NULL; }\\nint entry_holds(const void *o) { uintptr_t k = (uintptr_t)o; return serial_table_holds(o) || (g_ghost_held.n && nvn_hm_get(&g_ghost_held, &k)); }\\nint tex_object_pinned(id o) { uintptr_t key = (uintptr_t)(__bridge void *)o; return o && nvn_hm_get(&g_tex_pin_objects, &key) != NULL; }\",\"new\":\"typedef struct { unsigned refs; void *object; } tex_pin;\\nstatic nvn_hmap g_tex_pins = {.klen = 8}, g_tex_pin_objects = {.klen = sizeof(uintptr_t)};\\n\\n// Active g_treg buffer-texture roots (treg_t.view_tbuf_root): retired buffer textures stay in g_alias without g_ghost entries, so alias_take_over uses this refcount to spare\\n// still-registered buffer textures while reclaiming dead transient ones whose descriptor slots were overwritten. Own leaf lock (safe under g_rmu or g_smu, never nests other locks).\\nstatic os_unfair_lock g_treg_held_lk = OS_UNFAIR_LOCK_INIT;\\nstatic nvn_hmap g_treg_held = {.klen = sizeof(uintptr_t)};\\nvoid own_treg_hold(const void *o, int d) {\\n    if (!o) return;\\n    uintptr_t k = (uintptr_t)o;\\n    os_unfair_lock_lock(&g_treg_held_lk);\\n    uintptr_t n = (uintptr_t)nvn_hm_get(&g_treg_held, &k);\\n    if (d > 0) nvn_hm_put(&g_treg_held, &k, (void *)(n + 1));\\n    else if (n > 1) nvn_hm_put(&g_treg_held, &k, (void *)(n - 1));\\n    else if (n) nvn_hm_del(&g_treg_held, &k);\\n    os_unfair_lock_unlock(&g_treg_held_lk);\\n}\\nstatic int treg_table_holds(const void *o) {\\n    if (!o) return 0;\\n    uintptr_t k = (uintptr_t)o;\\n    os_unfair_lock_lock(&g_treg_held_lk);\\n    int r = nvn_hm_get(&g_treg_held, &k) != NULL;\\n    os_unfair_lock_unlock(&g_treg_held_lk);\\n    return r;\\n}\\n\\nint serial_table_holds(const void *o) { uintptr_t k = (uintptr_t)o; return nvn_hm_get(&g_by_serial_held, &k) != NULL; }\\nint entry_holds(const void *o) { uintptr_t k = (uintptr_t)o; return serial_table_holds(o) || (g_ghost_held.n && nvn_hm_get(&g_ghost_held, &k)); }\\nint tex_object_pinned(id o) { uintptr_t key = (uintptr_t)(__bridge void *)o; return o && nvn_hm_get(&g_tex_pin_objects, &key) != NULL; }\"},{\"old\":\"            if (!memcmp(k, nk, sizeof *k)) continue;\\n            g_alias_looks++;\\n            void *val = nvn_hm_get(&g_alias, k); if (!val) continue;\\n            if (alias_recent_locked(k, frame, sub) || serial_table_holds(val)) continue;\\n            ks[n++] = *k;\\n        }\\n    }\",\"new\":\"            if (!memcmp(k, nk, sizeof *k)) continue;\\n            g_alias_looks++;\\n            void *val = nvn_hm_get(&g_alias, k); if (!val) continue;\\n            // Buffer textures are zero-copy views over the pool's MTLBuffer with no private copy, so overlapping buffer textures still registered in g_treg legitimately coexist\\n            // while dead transient ones whose descriptor slots were overwritten remain reclaimable once idle.\\n            if (alias_recent_locked(k, frame, sub) || serial_table_holds(val) ||\\n                (nk->d.target == NVN_TEXTURE_TARGET_BUFFER && k->d.target == NVN_TEXTURE_TARGET_BUFFER && treg_table_holds(val))) continue;\\n            ks[n++] = *k;\\n        }\\n    }\"},{\"old\":\"        }\\n        CFRelease(gone);\\n    }\\n    for (uint32_t j = 0; j < n; j++) alias_del(&ks[j]);\\n    if (!nsers) own_note(0);\\n    g_alias_taken += n;\\n    return n;\\n}\",\"new\":\"        }\\n        CFRelease(gone);\\n    }\\n    int dropped_held_buf = 0;\\n    for (uint32_t j = 0; j < n; j++) {\\n        if (ks[j].d.target == NVN_TEXTURE_TARGET_BUFFER) {\\n            void *val = nvn_hm_get(&g_alias, &ks[j]);\\n            if (val && treg_table_holds(val)) dropped_held_buf = 1;\\n        }\\n        alias_del(&ks[j]);\\n    }\\n    if (dropped_held_buf) own_epoch();   // retired buffer-texture registrations live in g_alias without g_ghost entries\\n    else if (!nsers) own_note(0);\\n    g_alias_taken += n;\\n    return n;\\n}\"},{\"old\":\"    tex_put_locked(serial, o);\\n    pthread_mutex_unlock(&g_smu); return o;\\n}\\n\\n// sRGB / linear views (tex_mtl_'s twin of a shared texture). A view shares its parent's bytes only while the parent is in the sharing table: a parent that left it (evicted with its\\n// pool, taken over, upgraded) no longer holds the storage's bytes, and neither does the view. The parent's place there is checked in the same hold of g_smu as the view's entry\",\"new\":\"    tex_put_locked(serial, o);\\n    pthread_mutex_unlock(&g_smu); return o;\\n}\\nid own_alias_take_retired(const alias_key *k) {\\n    pthread_mutex_lock(&g_smu);\\n    id o = hm_get_id(&g_alias, k); if (o) alias_seen(k, own_hook_frame(), own_hook_submission());\\n    pthread_mutex_unlock(&g_smu); return o;\\n}\\nid own_alias_publish_retired(const alias_key *k, id o) {\\n    pthread_mutex_lock(&g_smu);\\n    uint64_t frame = own_hook_frame(), now = own_hook_submission(); id cur = hm_get_id(&g_alias, k);\\n    if (cur) { alias_seen(k, frame, now); o = cur; }\\n    else { alias_take_over(k, frame, now); alias_put(k, o, frame, now); }\\n    pthread_mutex_unlock(&g_smu); return o;\\n}\\n\\n// sRGB / linear views (tex_mtl_'s twin of a shared texture). A view shares its parent's bytes only while the parent is in the sharing table: a parent that left it (evicted with its\\n// pool, taken over, upgraded) no longer holds the storage's bytes, and neither does the view. The parent's place there is checked in the same hold of g_smu as the view's entry\"},{\"old\":\"    CFMutableSetRef sized = CFSetCreateMutable(NULL, 0, NULL);   // the textures counted\\n    for (uint32_t i = 0; i < g_alias.cap; i++) {\\n        void *v = g_alias.vals[i]; id o = (__bridge id)v;\\n        if (!v || entry_holds(v) || tex_object_pinned(o)) continue;\\n        s.entries++;\\n        alias_key k; memcpy(&k, g_alias.keys + (size_t)i * g_alias.klen, sizeof k);\\n        uintptr_t packed = (uintptr_t)nvn_hm_get(&g_alias_seen, &k);\",\"new\":\"    CFMutableSetRef sized = CFSetCreateMutable(NULL, 0, NULL);   // the textures counted\\n    for (uint32_t i = 0; i < g_alias.cap; i++) {\\n        void *v = g_alias.vals[i]; id o = (__bridge id)v;\\n        if (!v || entry_holds(v) || tex_object_pinned(o) || treg_table_holds(v)) continue;\\n        s.entries++;\\n        alias_key k; memcpy(&k, g_alias.keys + (size_t)i * g_alias.klen, sizeof k);\\n        uintptr_t packed = (uintptr_t)nvn_hm_get(&g_alias_seen, &k);\"},{\"old\":\"        alias_key *nk = realloc(ks, (n + 1) * sizeof *nk); if (!nk) ODIE(\\\"the dropped shared keys\\\");\\n        ks = nk; memcpy(&ks[n++], g_alias.keys + (size_t)i * g_alias.klen, sizeof *ks);\\n    }\\n    for (uint32_t j = 0; j < n; j++) alias_del(&ks[j]);\\n    free(ks);\\n    pthread_mutex_unlock(&g_smu);\\n}\",\"new\":\"        alias_key *nk = realloc(ks, (n + 1) * sizeof *nk); if (!nk) ODIE(\\\"the dropped shared keys\\\");\\n        ks = nk; memcpy(&ks[n++], g_alias.keys + (size_t)i * g_alias.klen, sizeof *ks);\\n    }\\n    int dropped_held_buf = 0;\\n    for (uint32_t j = 0; j < n; j++) {\\n        if (ks[j].d.target == NVN_TEXTURE_TARGET_BUFFER && treg_table_holds((__bridge const void *)obj)) dropped_held_buf = 1;\\n        alias_del(&ks[j]);\\n    }\\n    if (dropped_held_buf) own_epoch();\\n    free(ks);\\n    pthread_mutex_unlock(&g_smu);\\n}\"}]}]")
PROFILE = "# Stellar Blade Complete Edition (Switch 2, base v0)\n# Unreal Engine 4.26.2, SDK 21.4.0 (Ounce), NVN2, Bink 2. Format: see dm/games/README.md.\n\ntitle_id\t0400341027E14000\nprogram_id\t0400341027E14000\nname\tStellar Blade Complete Edition\nipa\tStellarBladeCompleteEdition.ipa\napp_category\tpublic.app-category.action-games\npad_layout\tfull\n\n# The NUP has no display-version metadata. The title screen shows 1.0.0.\nbuild\tv0\t1.0.0\tmain=7dd1a600b0d3d1a623d1f77c44eb8f25\tsubsdk2=c4bbc9e0ef506043dd933b3c540cafe3\tsdk=7a68b13d88183767fb9c7babffe89f3d\npackage\tv0\nshader_versions\tv0\n\n# The host supplies the DLSS and libc interfaces needed from the other two subsdks.\nmodules\tmain subsdk2 sdk\nromfs_marker\tSB/Content/Paks/pakchunk0-Sage.ucas\nzip_store\t.bk2:.pak:.png:.ucas:.utoc:.metallib\n\n# The Mac opens a 128 GiB alias region. The 4.375 GiB iPhone-sized layout aborts on the 62 GiB Unreal reservation.\nmem_reserve\t0x140000000\nmem_alias\t0x118000000\nmem_stack\t0x10000000\napp_pool\t0x240000000\nsys_resource\t0x5000000\n\n# The boot calls nvnDeviceSetDepthMode with near = 0.\ndepth_mode\tzero\nshader_groups\tShaderArchive-Global-=global ShaderArchive-=game\nshader_note\t0400341027E14000 shaders\n"

# Adapted directly from HookLink2iOS native-relink 247e7c7, with the SBlade2iOS
# memory fix from run 3 retained and the original game shader ABI unchanged.
BASE={"id":"1t9EeML8XAo1u84lI63QXGoQi6dkOiWuj","name":"SBlade2iOS-3-557a8a3b.ipa","size":4742035214,"sha256":"fd0986c79c0e06596b42966b200825d9b136a8c0ce8b8caef1786b76e4a75d2d","md5":"7d7107a0258cb262239b885c23f17ffe"}
CHAIN="23dc076cb453"
def replace_one(path,old,new):
    s=path.read_text()
    if s.count(old)!=1: fail("Source anchor mismatch: "+str(path)+" "+old[:120])
    path.write_text(s.replace(old,new,1))
def apply_runtime(engine):
    for p in UPSTREAM_PATCHES:
        path=engine/p["path"]
        for h in p["hunks"]: replace_one(path,h["old"],h["new"])
        print("[SBlade2iOS] verified upstream TextureBuffer backport:",p["path"],flush=True)
    svc=engine/"dm/host/hle_svc.c"
    replace_one(svc,"    uint64_t cap = alias_room();\n    if (!cap || r[param] <= cap) return;","    uint64_t cap = alias_room();\n#if TARGET_OS_IPHONE\n    if (cap > UINT64_C(0x300000000)) cap = UINT64_C(0x300000000);\n#endif\n    if (!cap || r[param] <= cap) return;")
    m=engine/"dm/gfx/nvn/nvn_mtl.m"
    # A service crash is not a permanent shader refusal: try the unspecialized
    # function once, then retry with exponential backoff (up to 30 s).
    # Never substitute an unrelated kernel or claim skipped writes are valid.
    replace_one(m,"    uint64_t loop_sub, loop_gpu; _Atomic int loop_reported;","    uint64_t cps_retry_after; unsigned cps_service_failures;\n    uint64_t loop_sub, loop_gpu; _Atomic int loop_reported;")
    replace_one(m,"        NSError *e = nil; uint64_t bt = bp_now(); ps = cps_new_b(cs->fn, off, &e);\n        g_bp_pso_n++;","""        uint64_t bt = bp_now();
        if (cs->cps_retry_after && bt < cs->cps_retry_after) return nil;
        NSError *e = nil; ps = cps_new_b(cs->fn, off, &e);
        if (!ps && err_compiler_died(e) && off) {
            NSError *fallback = nil;
            ps = cps_new_b(cs->fn, 0, &fallback);
            if (ps) MLOG("SBlade2iOS compute pipeline %s recovered without host function specialization", cs->key);
            else if (fallback) e = fallback;
        }
        g_bp_pso_n++;""")
    replace_one(m,"            if (!interrupted) cs->cps_failed = 1;\n            MLOG(\"[RED] failed to create compute pipeline for %s: %s (%s)\", cs->key, e.localizedDescription.UTF8String,\n                 interrupted ? \"this dispatch is skipped, a later dispatch can retry\" : \"its dispatches are skipped\");","""            if (!interrupted) cs->cps_failed = 1;
            else {
                unsigned n = ++cs->cps_service_failures;
                unsigned delay = n > 5 ? 30 : (1u << (n - 1));
                cs->cps_retry_after = bp_now() + (uint64_t)delay * UINT64_C(1000000000);
                MLOG("[RED] compute pipeline %s: compiler interrupted, retry in %u s (failure %u; dispatch skipped)", cs->key, delay, n);
            }
            if (!interrupted) MLOG("[RED] failed to create compute pipeline for %s: %s (dispatches skipped)", cs->key, e.localizedDescription.UTF8String);""")
    replace_one(m,"        pso_record(\"C\\t%s\\n\", cs->key);\n        if (cs->key[0]) pso_user_record","        cs->cps_retry_after = 0; cs->cps_service_failures = 0;\n        pso_record(\"C\\t%s\\n\", cs->key);\n        if (cs->key[0]) pso_user_record")
    replace_one(m,'if (cs && !ps) MLOG("[RED] background compute pipeline creation failed: %s", e.localizedDescription.UTF8String);','if (cs && !ps) MLOG("[RED] background compute pipeline %s creation failed: %s", cs->key, e.localizedDescription.UTF8String);')
    # No translator or game shader build is used here. The matching library
    # was verified on device; retain its ABI header, not upstream's new ABI.
    (engine/"dm/gfx/nvn/dmsh_chain.h").write_text('#define DMSH_CHAIN "'+CHAIN+'"\n')
def main():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    from drive_chunks import download_drive_file
    from mac_build import C,validate
    handoff=validate()
    assert handoff["mode"]=="runtime-repack-v2" and os.environ["GITHUB_REF"]=="refs/heads/SBlade2iOS"
    temp=Path(os.environ["RUNNER_TEMP"]); work=temp/"sblade-work"; out=temp/"sblade-output"; engine=temp/"sblade-engine"
    for p in (work,work/"logs",out,engine):p.mkdir(parents=True,exist_ok=True)
    source=temp/"run3.ipa"
    cred=service_account.Credentials.from_service_account_info(json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"]),scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api=build("drive","v3",credentials=cred,cache_discovery=False)
    meta=api.files().get(fileId=BASE["id"],fields="id,name,size,md5Checksum,parents",supportsAllDrives=True).execute()
    assert C["drive_folder_id"] in meta["parents"] and int(meta["size"])==BASE["size"] and meta["md5Checksum"]==BASE["md5"]
    download_drive_file(api,{**meta,**BASE},source,credentials=cred)
    assert source.stat().st_size==BASE["size"] and sha256(source)==BASE["sha256"]
    print("[SBlade2iOS] source run 3 verified; no RomFS, workspace, NSO rewrite or guest shader compilation",flush=True)
    original=work/"original-DmIOS"; origdm=work/"original_dm"; origdm.mkdir(); patches=work/"original_rewritten"; patches.mkdir()
    package=work/"package"
    def shader_digest(z,name):
        with z.open(name) as f:return hashlib.file_digest(f,"sha256").hexdigest()
    with zipfile.ZipFile(source) as z:
        marker=z.read(BUNDLE+"romfs.id")
        fields=dict(p.split("=",1) for p in marker.decode().split()[1:] if "=" in p)
        assert fields.get("title")==TITLE and fields.get("size")==str(handoff["romfs"]["size"])
        names=z.namelist()
        assert BUNDLE+"msl/b-"+CHAIN+".img" in names and not any(n.lower().endswith("/romfs.img") for n in names)
        libname=BUNDLE+"msl/b-"+CHAIN+".img"
        libhash=shader_digest(z,libname)
        plist=plistlib.loads(z.read(BUNDLE+"Info.plist"))
        extract_member(z,BUNDLE+"DmIOS",original,1_500_000_000)
        for info in z.infolist():
            if info.is_dir():continue
            path=Path(info.filename)
            assert not path.is_absolute() and ".." not in path.parts and path.parts[0]=="Payload"
            if info.filename.startswith(BUNDLE+"dm/"):
                extract_member(z,info.filename,origdm/info.filename[len(BUNDLE+"dm/"):],256*1024*1024)
            extract_member(z,info.filename,package/path)
            mode=(info.external_attr>>16)&0o777
            if mode:(package/path).chmod(mode)
        guest=extract_guest_sections(original,source,z,patches)
        fix=(patches/"main.fixups.tsv").read_text()
        assert "# UE_REGION_RET\t0x87cb258" in fix and "# UE_MALLOC_VT\t" in fix
        methods={i.filename:i.compress_type for i in z.infolist() if not i.is_dir()}
    cmd(["git","init","-q",engine])
    cmd(["git","-C",engine,"fetch","--depth","1",C["engine_repo"],PIN])
    cmd(["git","-C",engine,"checkout","--detach","FETCH_HEAD"])
    apply_runtime(engine)
    profile=engine/"dm/games"/TITLE;profile.mkdir(exist_ok=True)
    (profile/"game.tsv").write_text(PROFILE)
    for p in origdm.iterdir():
        if p.is_file() and p.name in ("shader_map.tsv","shader_pairs.tsv","pso_pairs.tsv","c1_full.tsv","cb_extent.tsv","pso_manifest.tsv.gz","pso_manifest.tsv"):
            shutil.copy2(p,profile/p.name)
    os.environ.update(DM_GAMES_DIR=str(profile.parent),DM_GAMES_FIRST="1",DM_GAME=TITLE)
    executable,buildlog,checked=generate_and_build(engine,work,patches,plist,original)
    shutil.copy2(buildlog,work/"logs/native-xcodebuild.log")
    app=package/BUNDLE
    oldexe=app/"DmIOS"
    ent=work/"entitlements.plist"
    # Preserve original entitlement request, including increased memory.
    e=subprocess.run(["codesign","-d","--entitlements",":-",str(oldexe)],capture_output=True,check=True)
    if e.stdout.strip():
        ent.write_bytes(e.stdout);plistlib.loads(ent.read_bytes())
    else:
        ent.write_bytes(plistlib.dumps({"com.apple.developer.kernel.increased-memory-limit":True}))
    shutil.copy2(executable,oldexe);oldexe.chmod(0o755)
    # Preserve the original launcher, icon, Metal libraries and all game files.
    for fw in sorted((app/"Frameworks").glob("*.framework")):
        cmd(["codesign","--force","--sign","-","--timestamp=none",fw])
    cmd(["codesign","--force","--sign","-","--timestamp=none","--entitlements",ent,app])
    cmd(["codesign","--verify","--deep","--strict",app])
    checked=assert_guest_pages_identical(original,oldexe)
    ipa=out/"SBlade2iOS.ipa"
    with zipfile.ZipFile(ipa,"w",allowZip64=True) as z:
        for p in sorted((package/"Payload").rglob("*")):
            if p.is_file():
                n=p.relative_to(package).as_posix()
                method=methods.get(n,zipfile.ZIP_DEFLATED)
                z.write(p,n,compress_type=method,compresslevel=6 if method==zipfile.ZIP_DEFLATED else None)
    with zipfile.ZipFile(ipa) as z:
        assert z.read(BUNDLE+"romfs.id")==marker
        assert shader_digest(z,libname)==libhash
        assert not any(n.lower().endswith("/romfs.img") for n in z.namelist())
    report={**{k:C[k] for k in ("project","title_id","package_version","engine_pin","patch_id")},"github_sha":os.environ["GITHUB_SHA"],"run_id":os.environ["GITHUB_RUN_ID"],"ipa_sha256":sha256(ipa),"ipa_size":ipa.stat().st_size,"romfs_sha256":handoff["romfs"]["sha256"],"repack_base_sha256":BASE["sha256"],"source_run":3,"shader_chain":CHAIN,"shader_image_sha256":libhash,"shader_recompiled":0,"guest_sections_verified":checked,"game_code_rewritten":False,"romfs_downloaded":False,"runtime_patch":"c3fb279 TextureBuffer + compute compiler retry fallback/backoff","device_tested":False}
    (out/"build-report.json").write_text(json.dumps(report,indent=2))
    print("[SBlade2iOS] HOST-ONLY REPACK OK: unchanged guest sections and Metal SHA-256; zero guest shaders recompiled.",flush=True)
if __name__=="__main__":main()
