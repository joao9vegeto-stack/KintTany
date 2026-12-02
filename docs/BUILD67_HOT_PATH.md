# Build 67 — exact hot-path optimization

Build 66 on A19 Pro: FSR actually active, 510 cached shaders, 488 known pipelines, preload 555 ms. Present windows 32.99, 23.20, 25.66 ms; thermal serious from guest start, cap 50 then 45; fence stalls 52/55 ms. 1080p video mode did not change the 720p guest frontbuffer. Preserve FBO, disabled risky descriptor/binding/skip paths, existing shader storage, save layout and thermal protection.

* Pass access replaces per-page loops with 64-bit range masks and sparse reset. Same 4 KiB tracking, unknown-write/overflow/out-of-range rejection and first-draw replay. No synchronization/barrier or upload ordering changes.
* Constant register block writes compare exact endian-converted chunks even above 64 words, avoiding invalidation on equal large blocks. Changed chunks are installed exactly; scalar path avoids a 64-word scratch buffer. Keep original base scalar register write and all fetch-register invalidation.
* Host preflight now includes the original Build 66 tracker as an oracle, 200,000 seeded operations, word boundary and full range tests, and exact swap/constant tests. Local equivalent tests passed with clang++ UBSan; ASan could not reserve shadow memory in the sandbox. No claim of a measured iPhone FPS improvement yet.

Sources: Apple Metal command buffers and game performance guidance; pinned ReXGlue fork register write paths; Build 66 device log. Future measurement: identical area, cold/warm runs, record FPS percentiles, thermal, fence stalls, constant counts. MetalFX gameplay integration and native Metal backend remain separate projects. Do not infer 1080p internal rendering from guest video mode.
