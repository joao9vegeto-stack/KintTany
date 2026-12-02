# Build 61: sustained performance and touch edge delivery

Evidence from Build 60 supplied log, 2026-12-02: 487 guest shaders and 463 pipeline descriptions restored in 496 ms; 30,082,497-byte MoltenVK cache loaded, later 31,074,818 bytes saved. Effective cap stayed 60, thermal state 1 throughout. Last 600-refresh window: median 33.51 ms, p95 45.45 ms, p99 58.69 ms. CP draw processing 64.6% in last 30s window; present 9.4ms/swap. Largest shared upload rate 88.61 MiB/s. Three ~2s outliers coincide with explicit lifecycle suspends/resumes; remaining max 503.06 ms. GPU span telemetry did not appear.

Changes:
* Fixed-size per-digital-control edge FIFO: preserve real down/up transitions across guest polls; 35ms minimum displayed state, bounded 600ms backlog, never generate autonomous repeats. Visual HUD does not consume FIFO. Clear on cancellation, editor/controller changes, background. Host unit tests cover missed short press, rapid taps, holds, independent controls, cancellation, expiration, overflow.
* Exact bit comparisons for small pure shader constant writes, grouped contiguous uniform copies. No texture/fetch invalidation changes, no stale pointer/descriptor reuse. Report unchanged writes and copied uniform bytes/runs.
* Sample GPU frame start/end every 8 guest frames without per-draw timestamp queries, retain existing nonblocking readback. Exclude lifecycle-crossing presentation intervals from cadence; report excluded interval explicitly.
* Log touch real vs delivered down/up, B counts, max poll gap, backlog expiry/overflow, delivery delay. All automatic. Keep old logs and diagnostic settings.

References: SDL event-vs-current-state behavior https://wiki.libsdl.org/SDL3/SDL_GetKeyboardState and https://wiki.libsdl.org/SDL3/SDL_GetGamepadButton ; Apple TBDR https://developer.apple.com/documentation/metal/tailor-your-apps-for-apple-gpus-and-tile-based-deferred-rendering ; NFSMW-iOS https://github.com/bep1s69/nfsmw-ios/blob/main/tools/ios/patch_ios_upload_batch.py (full render-pass upload hoisting requires dependency tracking; not ported blindly).
