# DK2iOS — Donkey Kong Bananza native iOS recovery

This branch continues Kleo2iOS at 5dc780be7b769d93821b41928819b3a36dddd091. The old branch is a rollback reference and is not modified. Active automatic workflow: .github/workflows/kleo2ios-shell-repack.yml, only DK2iOS and only kleo2ios-recovery.json. Other inherited workflows and the original Colab handoff are historical, with their original branch guards; do not run the old Colab notebook to obtain current DK2iOS IPAs.

## Verified previous build

Run 47474205922 succeeded. Native framework changed from SHA-256 0be01bbada5dd7f8d1d4e090a4fb1b805010b4294a8c961e618c81737b7726a3 to 6a95aff1347fbdf06558736af331951075a0cddbfe165aa62318cabdbcc88f94 before signing. Six guest sections and shader resources passed hash comparison. NX2Apple v1.5.3 shell was built. Device execution is not yet verified.

## Current changes

- Relink the FH host, retaining shader chain 89f44f9b6bb0 and original game instructions; new shell uses NX2Apple v1.5.3.
- Transplant HookLink X3's actual guest_host_margin/guest_file_wanted policy from ee3ce6a02bc737d38795f0a96cce494cee7a799c, with exact source anchors. The guest file decision includes host GPU/runtime memory (50% of guest pool by default), not just the pool. Keep older 5 GiB disk watchdog, not the newer 2 GiB policy which relies on dirty-page accounting and hole punching not yet backported.
- Try real 9/8/7 GiB file-backed pools only when enough disk is available (14/13/12 GiB respectively). Preserve the legacy fallback and log actual layout. No fabricated memory, no entitlement bypass, no game data deletion. Free 15 GiB before testing.
- IPA name DonkeyKongBananza-DK2iOS.ipa; same bundle ID and external game paths so existing data can be retained.
- Do not label the old shader image as the HookLink chain b6112b954691 or new chain da51882ee408. Full graphics runtime migration needs a matching compiled cache or a new shader build. No such cache has been verified.

Crash acceptance: real-device log must show effective pool/backing, pass main+0x40115c, enter playable first area and remain stable. A successful Xcode build does not establish that.

## Historical instructions

The original Kleo2iOS build and Colab documentation is preserved in the old branch and in inherited files. It uses the old engine and may recompile shaders; not the active DK2iOS recovery pipeline.

## V5 (2026-12-05)
Device log for v3: 3.42 GiB free; fallback 5.25 GiB anonymous; heap 5.19 GiB; same main+0x40115c. The V4 Actions run 47478193986 failed due to raw upstream static profile macro anchor versus NX2Apple dynamic profile. V5 ports the complete X3 file memory subsystem, including dirty-page and unbacked accounting, sparse hole punching and delayed alias reclaim. It adapts the pool to dm_profile()->app_pool; watchdog default 3 GiB, larger pool requires pool+3 GiB free (12 GiB for 9 GiB). The dedicated portrait screen replaces the scroll/matched-geometry library entirely for a single title. No save, DLC or ROMFS deletion; preserve shader hashes. V5 is not a proven crash fix: the current device's 3.42 GiB free is insufficient for the larger pool, and iOS 26 may refuse the reservation. Full graphics runtime migration remains blocked by shader ABI.

## V6 — 2026-12-05
Device V5: 7.63 GiB real free, 8.2 GiB purgeable-inclusive, 1.06 GiB dirty, 0.00 GiB on-disk backing allocation, 692 MiB footprint; same VoxelSceneHeap NULL. The V5 pool+3 GiB gate prevented all larger VA attempts. V6 admits sparse allocations with 3 GiB guard plus 1 GiB startup headroom, probes real 9/8/7.5/7/6.5/6.25/6/5.75/5.5 GiB pools, tests 512 MiB independent host VA, retries smaller on backing refusal, and samples dirty pages every 2s under pressure. No artificial capacity, no entitlement changes, no null-pointer bypass, no shader or guest code rebuild. Actual device address-space restrictions may still reject all pools; success must be verified in gameplay.

## V7 — 2026-12-05
V6 device test confirms native gameplay and complete 9 GiB sparse pool at 6.65 GiB free. The later 20 fps plateau is accompanied by actual GPU p50 40.54–43.23 ms, game interval 3, thermal state 1, stable disk allocation ~2.96 GB. The prior run was docked (saved preference). Backport the real SDK GetCurrentGraphicsScale tier from HookLink NXNative: selectable native tier 0/1/2, default 2 (2/3 framebuffer size, game dynamic-resolution bias), independent of docked/handheld. Stable 60 Hz display link default retains game-selected 1/2/3 intervals; adaptive link can be restored. Expose existing segment sizing (default 64 unchanged) and optional wait ledger. No forced 30/60 simulation cap, no guessed renderer scale env, no shader recompilation, no guest binary changes. Tier 2 and link policy are not yet device-qualified; image quality can be traded for GPU headroom. V6 memory algorithm is unchanged.

## V8 — 2026-12-05
V7 log: real 9 GiB pool and tier 2 confirmed (1920x1080 internal attachment vs 2304x1296 in V6). Last line is watchdog exit 87, not a guest SIGSEGV: 4.3 GiB raw, 5.9 GiB important, 2.9 GiB unbacked dirty. Retain 3 GiB startup target, refresh dirty and filesystem measurements before a stop, use actual floor 1.5 GiB and projected raw/important floors 1/2.5 GiB for default policy. Failed capacity query and explicitly higher guard remain conservative. No deletion, no disabling watchdog, no changes to game data, shader ABI, pool, or V7 graphics tier. Nine native C policy cases in unit test. Actual ability to continue under storage pressure depends on iOS reclaiming capacity; this is not a guarantee of stable gameplay.

## V9 — sustained gameplay
V7 second session: 35708 frames / 827 s; serious thermal state at 266 s. Frame 2100 GPU 11.01 ms at 60 fps; frame 24000 GPU 38.46 ms, submit 16.25 ms, 20.2 fps. Mesh aggregation dropped from 189657/189657 to 43818/126190 draws. Correlation, not proof of sole cause. Backport a conservative subset of HookLink's read-only fragment mesh grouping: constant buffers only, flush before fragment table changes, retain unchanged fragment arguments, original color/stencil/depth constraints. Existing shader ABI unchanged; rollback toggle; expose existing MetalFX game upscaler with fallback and enable wait ledger. No forced intervals. V8 storage policy retained. Device validation required.

## V10 — allocator wait reduction (2026-12-05)
V9 device log: 60 fps until frame 3679 (138.25 s runtime clock); frame 5400 29.9 fps, GPU p50 25.28 ms, allocator wait 7.208 ms/frame, thermal 0. Frame 6300 27.2 fps; graceful exit, no crash. Mesh draws remained 100% grouped in some slow windows; cannot attribute all drops to mesh grouping. The game requests intervals 1/2/3. Both game MetalFX and presentation MetalFX were selected; latter costs around 3.8 ms in slow windows. Backport frame-local allocator reuse from HookLink, capped at four sequential submissions per allocator, 32 MiB admission threshold and 32 visibility slots, retain 128 post records and fence-safe reset. Disable presentation MetalFX by default when game MetalFX selected, even if a saved setting asks for it; explicit opt-in allows A/B. Keep V8 storage, V9 mesh, guest binaries and shader chain intact. No forced FPS or frame generation. Device qualification pending.
