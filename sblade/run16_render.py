"""SBlade2iOS Run 16: evidence-based PSO seeds and guarded DLSS atlas experiment."""
import gzip, json, re
from pathlib import Path

PATCHES = [{"path":"dm/gfx/nvn/nvn_mtl.m","old":"static dlss_scaler *dlss_scaler_for(const p_dlss *c, id<MTLTexture> col, id<MTLTexture> dep, id<MTLTexture> mot, id<MTLTexture> out, id<MTLTexture> bias, NSUInteger iw, NSUInteger ih) {","new":"static dlss_scaler *dlss_scaler_for(const p_dlss *c, id<MTLTexture> col, id<MTLTexture> dep, id<MTLTexture> mot, id<MTLTexture> out, id<MTLTexture> bias, NSUInteger iw, NSUInteger ih, int atlas) {"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    const int out_mv = dlss_motion_is_output_res(c, mot, iw, ih, out.width, out.height);","new":"    NSUInteger ow = atlas ? (NSUInteger)c->ow : out.width, oh = atlas ? (NSUInteger)c->oh : out.height;\n    const int out_mv = dlss_motion_is_output_res(c, mot, iw, ih, ow, oh);"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    NSUInteger key[11];","new":"    NSUInteger key[12];"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    NSUInteger key[11] = {col.pixelFormat, dep.pixelFormat, mot.pixelFormat, out.pixelFormat, bias ? bias.pixelFormat : 0, bw, bh, out.width, out.height, c->flags, (NSUInteger)native_out_mv};\n    float s_lo = MIN((float)out.width / (float)iw, (float)out.height / (float)ih), s_hi = MAX((float)out.width / (float)iw, (float)out.height / (float)ih);","new":"    if (atlas) { bw = iw; bh = ih; }\n    NSUInteger key[12] = {col.pixelFormat, dep.pixelFormat, mot.pixelFormat, out.pixelFormat, bias ? bias.pixelFormat : 0, bw, bh, ow, oh, c->flags, (NSUInteger)native_out_mv, (NSUInteger)atlas};\n    float s_lo = MIN((float)ow / (float)iw, (float)oh / (float)ih), s_hi = MAX((float)ow / (float)iw, (float)oh / (float)ih);"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"        prev->key[7] == key[7] && prev->key[8] == key[8] && prev->key[9] == key[9] && prev->key[10] == key[10];\n    const int staged = same_output && (prev->staged || prev->key[5] != bw || prev->key[6] != bh) &&\n        dlss_can_stage(c, col, dep, mot, bias, iw, ih, out.width, out.height, out_mv);\n    if (staged) { key[5] = bw = out.width; key[6] = bh = out.height; }","new":"        prev->key[7] == key[7] && prev->key[8] == key[8] && prev->key[9] == key[9] && prev->key[10] == key[10] && prev->key[11] == key[11];\n    const int staged = atlas || (same_output && (prev->staged || prev->key[5] != bw || prev->key[6] != bh) &&\n        dlss_can_stage(c, col, dep, mot, bias, iw, ih, ow, oh, out_mv));\n    if (staged && !atlas) { key[5] = bw = ow; key[6] = bh = oh; }"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    e->lo = MIN(s_lo, MAX(MIN((float)out.width / (float)bw, (float)out.height / (float)bh), [MTLFXTemporalScalerDescriptor supportedInputContentMinScaleForDevice:g_dev]));\n    e->hi = MAX(s_hi, [MTLFXTemporalScalerDescriptor supportedInputContentMaxScaleForDevice:g_dev]);","new":"    e->lo = MIN(s_lo, MAX(MIN((float)ow / (float)bw, (float)oh / (float)bh), [MTLFXTemporalScalerDescriptor supportedInputContentMinScaleForDevice:g_dev]));\n    e->hi = MAX(s_hi, [MTLFXTemporalScalerDescriptor supportedInputContentMaxScaleForDevice:g_dev]);"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    d.inputWidth = bw; d.inputHeight = bh; d.outputWidth = out.width; d.outputHeight = out.height;","new":"    d.inputWidth = bw; d.inputHeight = bh; d.outputWidth = ow; d.outputHeight = oh;"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    dlss_scaler *e = dep && mot && !bilinear ? dlss_scaler_for(c, col, dep, mot, out, bias, iw, ih) : NULL;","new":"    // Stellar Blade's opening uses an oversized 1280x2048 backing for a\n    // 1280x720 network. A bounded experiment uses the declared network\n    // output, preserving the rest of the backing. Other layouts stay original.\n    // Run 18: legacy value 0 and value 1 both enable the verified rectangle.\n    // Value 2 is a diagnostic opt-out; bilinear fallback also keeps the rectangle.\n    int atlas = 0;\n    const char *sb_atlas = getenv(\"DM_SB_DLSS_ATLAS\");\n    if (dep && mot && ((c->ow == 1280 && c->oh == 720) || (c->ow == 1920 && c->oh == 1080)) &&\n        col.height == 2048 && dep.height == 2048 && col.width >= iw && dep.width >= iw &&\n        out.width == (NSUInteger)c->ow && out.height == 2048 &&\n        mot.width == (NSUInteger)c->ow && mot.height == (NSUInteger)c->oh &&\n        iw > 0 && ih > 0 && iw <= (NSUInteger)c->ow && ih <= (NSUInteger)c->oh &&\n        out.textureType == MTLTextureType2D && out.sampleCount == 1 && !mtl_fmt_block(out.pixelFormat)) {\n        int origin = 1;\n        for (int k = DLSS_COLOR; k <= DLSS_BIAS; k++) if (c->base[k][0] || c->base[k][1]) origin = 0;\n        float sx = (float)c->ow / iw, sy = (float)c->oh / ih;\n        float low = [MTLFXTemporalScalerDescriptor supportedInputContentMinScaleForDevice:g_dev];\n        float high = [MTLFXTemporalScalerDescriptor supportedInputContentMaxScaleForDevice:g_dev];\n        int valid = origin && sx >= low && sy >= low && sx <= high && sy <= high &&\n            dlss_motion_is_output_res(c,mot,iw,ih,c->ow,c->oh) &&\n            dlss_can_stage(c, col, dep, mot, bias, iw, ih, c->ow, c->oh, 1);\n        static int noted; if (!noted++) MLOG(\"SBlade2iOS atlas: network %dx%d backing %lux%lu, content %lux%lu, origin/extent verified=%d; experiment %s\",\n            c->ow,c->oh,(unsigned long)out.width,(unsigned long)out.height,(unsigned long)iw,(unsigned long)ih,valid,sb_atlas ?: \"0\");\n        atlas = valid && (!sb_atlas || strcmp(sb_atlas,\"2\"));\n    }\n    dlss_scaler *e = dep && mot && !bilinear ? dlss_scaler_for(c, col, dep, mot, out, bias, iw, ih, atlas) : NULL;\n    id<MTLTexture> atlas_real = nil;\n    if (e && atlas && !e->inputs[DLSS_OUTPUT]) {\n        MTLTextureDescriptor *d = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:out.pixelFormat width:e->sc.outputWidth height:e->sc.outputHeight mipmapped:NO];\n        d.storageMode = MTLStorageModePrivate;\n        d.usage = e->sc.outputTextureUsage | MTLTextureUsageShaderWrite | MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;\n        e->inputs[DLSS_OUTPUT] = [g_dev newTextureWithDescriptor:d];\n        if (e->inputs[DLSS_OUTPUT]) res_add(e->inputs[DLSS_OUTPUT]);\n        else e = NULL;\n    }"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    if (!e) {\n        NVNcopyRegion sr = {c->base[DLSS_COLOR][0], c->base[DLSS_COLOR][1], 0, (int)iw, (int)ih, 1}, dr = {c->base[DLSS_OUTPUT][0], c->base[DLSS_OUTPUT][1], 0, (int)out.width, (int)out.height, 1};","new":"    if (e && atlas) { atlas_real = out; out = e->inputs[DLSS_OUTPUT]; }\n    if (!e) {\n        NVNcopyRegion sr = {c->base[DLSS_COLOR][0], c->base[DLSS_COLOR][1], 0, (int)iw, (int)ih, 1}, dr = {c->base[DLSS_OUTPUT][0], c->base[DLSS_OUTPUT][1], 0, atlas ? c->ow : (int)out.width, atlas ? c->oh : (int)out.height, 1};"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    if (!dlss_full) ua_before_read(c->tex[DLSS_OUTPUT], out);\n    fam_prepare_write(out, dlss_full);","new":"    if (atlas_real) { ua_before_read(c->tex[DLSS_OUTPUT], atlas_real); fam_prepare_write(atlas_real, 0); }\n    else if (!dlss_full) ua_before_read(c->tex[DLSS_OUTPUT], out);\n    fam_prepare_write(out, dlss_full);"},{"path":"dm/gfx/nvn/nvn_mtl.m","old":"    if (!dlss_queue_encode(encode_scaler)) {\n        mfx_order(g_cb, nil, MTLOriginMake(0, 0, 0), MTLSizeMake(0, 0, 0), nil);\n        rec_cb_block(g_cb, encode_scaler);\n    }\n    ua_note_write(c->tex[DLSS_OUTPUT], out, 0, 0);","new":"    if (atlas_real || !dlss_queue_encode(encode_scaler)) {\n        mfx_order(g_cb, nil, MTLOriginMake(0, 0, 0), MTLSizeMake(0, 0, 0), nil);\n        rec_cb_block(g_cb, encode_scaler);\n    }\n    if (atlas_real) {\n        mfx_order(g_cb, out, MTLOriginMake(0, 0, 0), MTLSizeMake(ow, oh, 1), atlas_real);\n        static int once; if (!once++) MLOG(\"SBlade2iOS atlas: temporal output copied into verified origin rectangle, %lux%lu\", (unsigned long)ow, (unsigned long)oh);\n    }\n    ua_note_write(c->tex[DLSS_OUTPUT], atlas_real ?: out, 0, 0);"},{"path":"dm/gfx/nvn/hle_nvn.c","old":"    int f = dlss_factor(b->method);\n    if (ow) *ow = dlss_ceil_div(b->w, f);\n    if (oh) *oh = dlss_ceil_div(b->h, f);","new":"    int f = dlss_factor(b->method);\n    int w = dlss_ceil_div(b->w, f), h = dlss_ceil_div(b->h, f);\n#if TARGET_OS_IPHONE\n    const char *q = getenv(\"DM_SB_DLSS_QUALITY\");\n    int pct = q ? atoi(q) : 0;\n    if (b->method == 0 && ((b->w == 1280 && b->h == 720) || (b->w == 1920 && b->h == 1080)) &&\n        (pct == 40 || pct == 50 || pct == 60 || pct == 67 || pct == 75 || pct == 85 || pct == 100)) {\n        w = ((b->w * pct / 100 + 7) / 8) * 8; h = ((b->h * pct / 100 + 7) / 8) * 8;\n        if (w > b->w) w = b->w; if (h > b->h) h = b->h;\n        static int once; if (!once++) LOG(\"[nvn] SBlade2iOS DLSS optimal input requested %d%%: %dx%d (actual evaluated extent is logged separately)\",pct,w,h);\n    }\n#endif\n    if (ow) *ow = w;\n    if (oh) *oh = h;"}]

def patch_host(engine, replace_one):
    for p in PATCHES:
        replace_one(engine/p["path"],p["old"],p["new"])

def recorded_pairs(text, stages, cap=256):
    pairs={}
    for row in text.splitlines():
        if not row.startswith("R\t"): continue
        fields=row.split("\t")
        if len(fields)<2 or len(fields[1])<176 or len(fields[1])>8192: continue
        try: raw=bytes.fromhex(fields[1])
        except ValueError: continue
        if len(raw)<88 or raw[48:52]!=bytes((0,1,0,0)): continue  # vertex, fragment, unmerged, no side fragment
        try:
            vs=raw[:24].split(b"\0",1)[0].decode("ascii")
            fs=raw[24:48].split(b"\0",1)[0].decode("ascii")
        except UnicodeDecodeError: continue
        if not re.fullmatch(r"[0-9a-f]{16}_b",vs) or not re.fullmatch(r"[0-9a-f]{16}_b",fs):continue
        v,f=vs[:-2],fs[:-2]
        if stages.get(v)!="vertex" or stages.get(f)!="fragment": continue
        pairs.setdefault((v,f),None)
        if len(pairs)>=cap: break
    return list(pairs)

def install_recorded_pairs(app):
    dm=app/"dm"
    paths=[dm/"pso_manifest.tsv.gz",dm/"pso_manifest.tsv"]
    seed=next((p for p in paths if p.is_file()),None)
    if not seed:return {"pairs":0,"reason":"no seed manifest"}
    raw=seed.read_bytes(); text=(gzip.decompress(raw) if raw.startswith(b"\x1f\x8b") else raw).decode("utf-8")
    stages={}
    for row in (dm/"shader_map.tsv").read_text().splitlines():
        r=row.split("\t")
        if len(r)>=4:stages[r[3]]=r[2]
    # nxnative uses pixel as the fragment stage in some maps.
    stages={k:("fragment" if v=="pixel" else v) for k,v in stages.items()}
    pairs=recorded_pairs(text,stages)
    if not pairs: return {"pairs":0,"reason":"no exact vertex/fragment key matches in recorded R rows"}
    # Keep existing static and cover records. A new kind ends a cover section.
    path=dm/"pso_pairs.tsv"
    existing=path.read_text() if path.exists() else ""
    rows="\n".join("\t".join(p) for p in pairs)
    path.write_text(existing.rstrip("\n")+"\n# kind: recorded-render-pairs\n"+rows+"\n")
    # The device requires shader_pairs.tsv to exist even if the pairs are in pso_pairs.tsv.
    if not (dm/"shader_pairs.tsv").exists():(dm/"shader_pairs.tsv").write_text("# No static pairs\n")
    return {"pairs":len(pairs),"manifest":seed.name,"source":"validated R records, no fabricated states","cap":256}

def selftest():
    a,b="0123456789abcdef","fedcba9876543210"
    raw=(a+"_b").encode().ljust(24,b"\0")+(b+"_b").encode().ljust(24,b"\0")+bytes((0,1,0,0))+bytes(64)
    row="R\t"+raw.hex()
    stages={a:"vertex",b:"fragment"}
    assert recorded_pairs(row+"\n"+row,stages)==[(a,b)]
    assert not recorded_pairs(row,{a:"compute",b:"fragment"})
    assert not recorded_pairs("R\t"+(raw[:50]+b"\x01"+raw[51:]).hex(),stages)
    print("recorded PSO seed parser: self-test passed")
if __name__=="__main__":selftest()
