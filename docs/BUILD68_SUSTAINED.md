# Build 68: sustained frame production and real presentation work reduction

Build 67 on device: FSR selected and presenter effect 2; 720p guest frontbuffer, 2622x1206 landscape FIFO swapchain with 3 images; 510 cached shaders and 488 pipelines loaded in 590 ms. Device began at thermal serious (2). Old cap 50 then 45 against 60 Hz display; 600-swap windows 32.90 and 24.95 ms average; second p95 36.97 ms. Refresh costs 12.8 ms/swap in one mixed window (not pure GPU time). 14.3M constant-write calls in 120-frame interval. No inference that GPU is too weak.

Changes:
- Move the existing limiter from before frame submission to scope exit after EndSubmission(true); timing stats exclude limiter sleep and early failed swaps do not sleep. Keep FIFO triple buffering, frame ownership and barriers intact. The GPU can execute the submitted frame during CPU idle.
- Thermal serious caps at 30 instead of non-divisor 45/50, 20 seconds of cooler OS state before restoration. Critical protection remains 20. This favors stable cadence rather than an unstable 60 label; no promise of 60 while serious.
- For the named float constant registers only, retain the base volatile write and derived Vulkan invalidation but avoid unrelated logger lookup and register side-effect branches. No bypass for scratch, coherency, gamma, fetch, bool/loop or unknown registers.
- FSR1 optional 1080 short-edge intermediate cap, exact aspect ratio and no downsampling of guest. Existing bilinear final pass stretches to display. Native FSR remains selectable. This reduces expensive FSR work, not game 3D resolution; no claim of new detail. Preserve CAS/bilinear.
- SDK exact pinned-source anchors checked, including simulated original pre-swap limiter. Build pipeline Python syntax and idempotence checks. No iPhone validation yet.

Sources: Apple ProMotion guidance https://developer.apple.com/documentation/quartzcore/optimizing-iphone-and-ipad-apps-to-support-promotion-displays ; Khronos swapchain guidance https://docs.vulkan.org/samples/latest/samples/performance/swapchain_images/README.html ; pinned ReXGlue command processor and presenter source (68d11470). Compare same gameplay location, both 30 and 60 modes, thermal state, full versus bounded FSR.
