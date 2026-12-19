# CH2iOS — Cuphead

Personal-backup build orchestration. Engine is checked out from exact upstream NXNative HEAD 08a5a9f694c56e31f7cea6224b7a4fc8c2658a7b; no other game's runtime patches or game binaries are included. GitHub cannot resolve the external commit as a KintTany parent, so this isolated wrapper uses a clean tree with an existing KintTany parent and a pinned upstream checkout.

Input: owned base NSP, update 1.3.7 (v655360), DLC The Delicious Last Course (AOC index 1), each optionally a RAR. Put own archives or NSPs in the cup Drive folder using names base.rar/update.rar/dlc.rar or base.nsp/update.nsp/dlc.nsp. Supply your own prod.keys in Colab's local runtime, never in GitHub. Run cup/colab/CH2iOS.ipynb. The notebook publishes verified assets and a manifest; only a subsequent commit of the validated manifest to cup/handoff.json starts the four Metal shards and final build. Original icon from control data; pt-BR; 26.0; separated RomFS and AOC. No game content is committed. No automatic download from third-party ROM sites.

The baseline uses upstream's registered memory settings, zero depth mode, and native ZCull fix. No FPS unlock or experimental engine patch; native 60 FPS is the target, not a device test result. GPU archive disabled for initial baseline (device compiles pipeline bases); no reduced/seen-only shader selection. Shards are merged before full assembly. Device validation remains pending.

## Durable Colab flow

Each authorized archive is downloaded, CRC-tested, extracted, and its NSP is uploaded under base.nsp/update.nsp/dlc.nsp and verified by size and MD5 with SHA-256 recorded before deleting the local RAR. Existing remote NSPs take precedence over their original RARs on reruns. Drive originals are preserved. Console shows numbered stages, actual transfer/hash progress, extraction heartbeat, upstream Linux progress and manifest validation. A complete handoff may be restored from Drive on a later Colab session. No remote game content is published to GitHub.

### Optional Drive source links
The single Colab cell exposes Base, DLC and Update fields for authenticated Google Drive file links to personal RAR/NSP backups. Existing canonical files in cup are reused first, so fields may be left blank on subsequent runs. Links are runtime inputs and are not committed to GitHub.

### Direct HTTPS sources
The same three runtime fields also accept direct HTTPS file URLs for authorized personal backups. The notebook streams data into Colab, validates RAR/PFS0 signatures, retries interrupted transfers (Range/If-Range when supported by the source), records hashes, and follows the same verified publication and cleanup pipeline. No URLs or tokens are committed. HTML landing pages and expired links are not supported.

### Existing local/Drive keys
The Colab reuses an existing personal prod.keys from the runtime or the cup/shared parent Drive folder (same source-key discovery as Nier2iOS). It never opens a manual upload dialog and never publishes keys to GitHub. NSP requires this input; Pragmata's NUP path does not. Existing NSPs and handoff are retained.

### Verified first build
Cuphead's control metadata selects Portuguese `pt` rather than `pt-BR`. All Linux handoff asset sizes, MD5 and SHA-256 match Drive metadata (3,131 shader keys). Mac requires the original extracted JPEG icon explicitly; no placeholder. Four shards, external RomFS/AOC, same pinned engine and Linux workspace.

### Deferred launcher boot
The first successful build's runtime and Metal caches are retained. The iOS front end now initializes its launcher independently of the presence of RomFS, using the same deferred-boot pattern as Prag2iOS. A valid matching RomFS is required to enable Play; refresh is manual or when returning to the foreground. The original icon, Portuguese language, external DLC and save paths remain unchanged.

### Title-specific external game directory
Use Documents/games/0100A5C00D162000/romfs.img and Documents/games/0100A5C00D162000/aoc/1.img. CH2iOS creates the directories at startup, checks the image identity there, and leaves existing root-level files and saves untouched. The launcher is visible before assets arrive. A workspace moved to the project's pipelines subfolder is accepted only after its parent and checksums match.

### Player controls
In-game menu has confirmed graceful quit (committed local saves retained and cloud sync requested). Startup settings offer 30/60/120 FPS (120 adaptive, experimental), SD/HD/FHD/2K/4K exact Metal output sizes plus a guest display-size request, and BT.2446 EDR HDR. Resolution/FPS require a new game session. Internal Unity render resolution and 120 FPS speed need device verification; no native HDR is claimed. Logs separately record EDR headroom, Metal drawable dimensions and NVN swapchain dimensions.

### Cache-safe player features
Runtime/UI changes now run only after the original shader build returns, immediately before the final native IPA packer. The active profile's fps_max is temporarily set to 120; the upstream shader input digest and generated host header are verified before Xcode, and the original profile bytes are restored even if packaging fails. The packaged launcher's options are checked before artifact publication. No derived or shader cache keys are forged or skipped.

### HDR and latency follow-up
HDR on defaults to Apple system tone mapping of BT.2446 content mastered at 1000 nits with matching 203-nit optical scale; previous live-EDR mode remains selectable. Actual screen headroom is never fabricated. Experimental latch/drain controls are optional and default off. The original Unity binary is audited read-only for Screen/Display resolution entry points, with report in logs/unity-resolution-audit.json. Resolution presets are explicitly Metal output sizes until the guest internal render path is verified. No new shader translation or guest rewrite.

### Native Unity resolution (build 11)
Nine same-size ARM64 patches reviewed against the original 1.3.7 binary and exact Linux rewrite SHA-256 cover display query, ScreenManager defaults/setter, color/depth sizing before allocation, swapchain and backbuffer. A reserved non-executable slot carries the selected resolution. Changes are limited to final packaging, original cache is restored, and signed Mach-O bytes are checked. Native default; compatibility FHD internal. Optional 120 FPS priority bypasses 4K MetalFX upscaling, and ready-allocator policy uses another GPU-completed slot when available. HDR1000 and safe quit preserved. Device validation pending.
