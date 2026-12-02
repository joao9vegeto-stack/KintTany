# Wolverine native optimization campaign

Scope: XOWUE2iOS, XEX SHA pinned by build script, iOS 26. Preserve FBO/staged memory and original guest CPU AOT. No CPU interpreter or JIT.

## Implemented, pending phone validation
- Build 57: rewind .xsh/.xpso, page-aligned per-draw vertex batch, original validity checks, event-driven Core Haptics, clockwise orientation.
- This revision: opaque device-local Vulkan pipeline cache, bounded 64 MiB, periodic checkpoint and normal shutdown; legacy correctness-critical argument migration (file preserved); display-linked phase steering at matching measured refresh; absolute timer fallback; synchronous occlusion timing and opt-in recent-result path; optional LLVM profile instrumentation/use.
- Experimental occlusion is OFF by default. Only real recent results from the same guest address are reused, never invented samples; first/stale results stay synchronous. Test visibility and shadows, GPU hangs, ring wrap. Enable explicitly with --xowue2ios_async_occlusion=true in user/ios_args.txt. No query batching until this is verified.

## PGO
Normal build unchanged. Set XOWUE2IOS_PGO_GENERATE=ON in the build environment for a training IPA. Exercise multiple levels, menus and cutscenes; exit normally to write Documents/XOWUE2iOS-<pid>.profraw. Merge on the same Xcode toolchain with xcrun llvm-profdata merge -o wolverine.profdata file.profraw. Set XOWUE2IOS_PGO_PROFILE to the absolute merged profile path for an optimized build. Use only the matching generated-source fingerprint; stale profile warnings fail the build. No representative profile is available yet.

## Gates still open
- P0: verify a second launch reuses nonzero shader/pipeline descriptions and opaque cache; measure uploads/encoder breaks. Do not disable write watches or alias guest memory. Capture actual runtime arguments and compare identical gameplay route.
- P1: compare 30/60 display cadence, 1% low, p95/p99 frame time, thermal state over at least 15 minutes; compare occlusion disabled/enabled on same route. Hardware haptics latency and rotation need device verification. Do not equate presentation FPS with unique guest frames.
- P2: true UE3 dynamic resolution requires validated game-specific settings or D3D viewport/render target hooks. XMOW-nx uses a different XEX SHA; do not copy addresses. MetalFX spatial requires Metal textures of matching format, usage, dimensions and command buffer ownership; Vulkan/Metal sharing and synchronization must be proved before integrating. Current CAS/FSR is fallback, not MetalFX.
- P2 FASTARGS: audit the same-title register-local pass against actual generated code, EH funclets, setjmp/longjmp, imports, and indirect calls. Do not globally enable nonvolatile register localization without tests.
- P3: map this exact XEX's D3D draw/clear/resolve/present/resource lock/unlock and query functions. Build isolated backend with native target/resolve registry, validate output and resource lifetime with A/B frame captures before replacing FBO. NativeXRenderer uses Vulkan/Diligent; it is not an iOS Metal backend. Gears 2 demonstrates double processing can regress FPS; bypass duplicate PM4 rendering only after correctness tests.

References:
- https://github.com/ramonDias07/XMOW-nx
- https://github.com/bep1s69/nfsmw-ios/blob/main/tools/ios/patch_ios_vblank_display.py
- https://github.com/bep1s69/nfsmw-ios/blob/main/tools/ios/patch_ios_occlusion_async.py
- https://github.com/santiquiroz/gears-of-war-2-pc-port/blob/master/docs/ANDROID.md
- https://github.com/CrownParkComputing/Xbox360-Native-Ports/blob/main/docs/REXGLUE_FORK_CHANGES.md
- https://github.com/ElGuslml/NativeXRenderer
- https://developer.apple.com/documentation/metalfx/mtlfxspatialscalerdescriptor
