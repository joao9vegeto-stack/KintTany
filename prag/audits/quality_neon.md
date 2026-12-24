# Next candidate (not dispatched)
Based on Run 51 source; uses exact Run 49 IPA and no shader replacements.
- ARM64 NEON index min/max (8/16/32-bit), bounded vector loads, scalar tail, unchanged empty-range and restart-index semantics. Mandatory differential regression on host. No estimated speed gain: the log does not attribute meaningful CPU time specifically to this routine.
- Optional read-only DLSS/MetalFX input audit for actual resolution, motion scale, jitter, exposure, reset, reversed depth, reactive mask. No changes to temporal inputs before evidence.
- Run 49 heavy interval F6500+: 17 GPU profiles, medians render 32.64 ms, compute/copy 18.96 ms, GPU span 58.38 ms. F8400 block GPU p50 56.56 ms / p95 78.88 ms. Thermal fair (1). Whole-encoder shader attribution is not individual shader duration.
- Existing FrameGen is custom Metal 4 interpolation (nvn_fg.inc), not Apple MTLFXFrameInterpolator. Need actual native rate and FG GPU cost before enabling. FPS_TARGET 30/60 may only change presentation if game profile lacks engine limit.
- Do not raise internal render resolution by modifying only scaler dimensions. Do not manufacture a reactive mask or flip motion vector signs without controlled validation. No geometry, shader, save or ABI changes.
- Run 51 must finish first; do not update the live branch while it is queued/running (cancel-in-progress).
