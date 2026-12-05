# Bananza recovery, 2026-12-04

The original IPA #9 and 6 GiB repack Actions artifacts are no longer listed.
This workflow is manual, requires the actual previously tested IPA and its SHA-256,
and never invokes the full build workflow. The Drive downloader uses 64 MiB chunks.
No other branches or handoff triggers are modified.

Evidence: December log shows 5.25 GiB guest pool and the same SIGSEGV at
main+0x40115c, x0=0, x8=0xc8. The original disassembly in Actions job
129624187536 confirms main+0x40114c calls the factory (0x202024 -> 0x64cebc),
which returns NULL; LDCLR dereferences offset 0xc8. The name at
main+0x1c105ab is VoxelSceneHeap. The allocation size in the crash is
0xb0e00000 (2830 MiB), not a shader issue. Do not skip the instruction
or fabricate a heap pointer. The new log spent 803.9s prebuilding pipelines,
21,221/21,225 bases, 4 deferred, 0 failed, yet crashed after the save.
Keep device pipeline archives; default to optional prebuild rather than
repeating a full startup compilation (existing saved settings may override).

Community reports: https://github.com/seedds/nxnative/issues/924
(handheld helps GPU; original 9 GiB app pool / 9.75 GiB reservation may
require actual Extended Virtual Addressing on iOS); 
https://github.com/seedds/nxnative/issues/1183 (33,600 frames on iPhone 18 Pro,
different engine and shader chain; not proof for iPhone 17 Pro).

The original framework has its host code linked inside it. Do not import
HookLink's X3/V4 game-specific engine or shader translator; the old chain
must stay immutable. Instead port the exact-ID Nintendo artwork technique,
shell-only repack, strict hashes, and safe performance defaults.
A separate native framework relink/allocator investigation is still needed
to make Bananza work on a device without Extended VA. The 6G preset
remains experimental and is not a fix. The optional full profile fails
closed if source lacks the actual entitlement; a signed plist alone is
not proof of OS authorization. Test on real device is mandatory.
