# Structural optimization: phase 1

Base Build 62. Reference NFSMW-iOS upload batching and XMOW-nx whole-program local register analysis; independently implemented conservative pass dependency tracker and leaf subset. Do not copy GPL source into the project.

- Uploads: experimental `--xowue2ios_batch_pass_uploads=true` in Documents/user/ios_args.txt, restart. Uses original staged snapshots, tracks every requested host-page range including the first draw, refuses overlap/writes/pending barriers/queries, groups disjoint copies before a normal pass in one barrier pair; default off until on-device A/B. Logs batched/ordinary counts and blocks. Transfer pass and unknown hazards remain original path.
- FASTARGS: candidate analysis runs in normal build. Set repository variable XOWUE2IOS_LEAF_ARGS=1 to apply a narrow straight-line integer leaf pass. No calls, memory, branches, EH, hooks or nonargument regs. Preserves all changed registers and public ABI. Full direct-call by-value ABI remains unimplemented. No global unsafe local-register flags.
- PGO: normal build uninstrumented. Repository variable XOWUE2IOS_PGO_GENERATE=ON produces instrumented IPA; use identical XEX, manifest and leaf args, train multiple gameplay paths and exit normally to write .profraw. Set XOWUE2IOS_PGO_GENERATE=OFF and XOWUE2IOS_PGO_RAW_DRIVE_FILE_ID to the private Drive raw profile, next branch run merges with same Xcode llvm-profdata and uses -fprofile-instr-use; mismatched/unprofiled code warnings are errors. Do not publish profile or proprietary sources. No real profile yet.
- MetalFX/Metal: opt-in empty Documents/user/metal_probe file invokes native offscreen clear, 320x180 -> 640x360 spatial scaling, single pixel readback and completion timing. Normal gameplay stays Vulkan/MoltenVK. This is a real Metal API test and reusable scaler, NOT an integrated game upscaler or a Direct3D renderer.
- Full native renderer remains an integration project: exact XEX differs from reference XMOW-nx; map game D3D calls and validate struct offsets, then capture resources/state/clears/draws/resolves and compare frames with the current renderer. Must preserve GPU/CPU synchronization, guest memory writes, queries, saves and cutscenes. Do not suppress original draws until actual replacement validated. Real dynamic internal resolution needs validated UE3 settings or render target hooks.

Sources:
https://github.com/bep1s69/nfsmw-ios/blob/main/tools/ios/patch_ios_upload_batch.py
https://github.com/ramonDias07/XMOW-nx/blob/main/tools/codegen/patch_local_regs.py
https://github.com/ElGuslml/NativeXRenderer/blob/main/docs/architecture.md
https://developer.apple.com/documentation/metalfx/mtlfxspatialscaler
https://llvm.org/docs/CommandGuide/llvm-profdata.html

## Launcher integration (Build 65)
Open Ajustes → Avançado before starting gameplay. The transfer batching toggle saves the registered CVar in the existing TOML settings; no ios_args.txt edits required. It is locked during gameplay to prevent changing dependency tracking mid-pass. The MetalFX diagnostic is a direct button, with GPU completion/readback result shown on screen; it does not require a marker file. Restore safe mode disables batching and the three older Vulkan acceleration flags, without changing saves. FASTARGS and PGO are compile-time features; the full native renderer and real dynamic resolution do not yet have a functional implementation, so no fake switches are exposed.
