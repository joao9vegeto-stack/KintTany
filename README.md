# SBlade2iOS — Stellar Blade Complete Edition
Title ID 0400341027E14000; Switch 2; base v0 (display 1.0.0), NUP; iOS 26.
Selective integration of HookLink2iOS (c514da9d96dc7e7f02fe27bbd0f5f0727ea7cc25) and XCXDE2iOS (e641c2d135e2c83ca442c4163ce2e4c6cbcb7bd7).
The former supplies the NUP/Switch 2 architecture and iOS entitlements; the latter supplies validated multipart RAR ingestion, 64 MiB Drive transport and rewrite/checkpoint reference utilities. No Zelda/Xenoblade game patches, handoff, translation, or workflow is inherited.
Use only game data you are authorized to use. Temporary URL tokens are not committed to this public repository.
Drive project folder: 1PXUIOl6kZP2WN9H61zz_rLRt_TSiLN1m.
Initial milestone: ingest a single NUP, verify its metadata, perform Linux survey, extraction, native rewrite, UE decoding and shader split where supported. Preserve diagnostics on failure. The official upstream engine is pinned in config.json (same commit for Linux and Mac). The Mac must validate heap/address regions and compile Metal.
Known blocker: upstream issue #3782 (UE4 LZ4 shader archive RT frequency 8, and ~62 GiB VA request). This is not yet a functioning port. Never skip unsupported shaders, fake shader counts, or transplant Zelda/Xenoblade executable patches.
The first build workflow remains gated on a validated Linux handoff. No action is triggered by creation of this branch.
