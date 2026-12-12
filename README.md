# Requiem2iOS
Isolated Nintendo Switch 2 → iOS bring-up for legally obtained local game dumps, based on SBlade2iOS infrastructure but using the registered RE Engine profile in nxnative. Source package is not stored in GitHub. No game content, access tokens, or download URLs in the repository.

Title ID: 0400A58024718000; registered v0; original RE Engine PAK reader; Portuguese (Brazil); iOS 26 deployment. The upstream profile needs a 40 GiB alias address reservation on iOS: extended virtual addressing and device memory remain unvalidated. No UE-specific patches, no reduced shader map and no forced memory hacks.

## Workflow
1. Colab: verify three RAR volumes, extract one NUP, inspect Title ID/version, upload source into the project's Drive folder in 64 MiB chunks, delete local RARs only after confirmed size and hash. Reuse the verified source on retry.
2. Colab: use the pinned upstream engine to unpack RomFS and embedded DLC, rewrite the registered modules, split SDF shaders, then stop at the native Metal compilation boundary. Upload separate romfs.img and linux-work.tar with verified hashes.
3. Commit only the verified requiem/handoff.json to Requiem2iOS. No build triggers on setup. The workflow rejects mismatched handoffs and Mac-side shader split/rewrites.
4. The Mac job has a 360 minute ceiling and a 265 minute absolute preparation/compile budget. If compilation stops, inspect logs and the Requiem2iOS-checkpoint artifact. To resume, add resume_run_id (numeric workflow run ID) to the same handoff and commit once. The cache is accepted only when exact inputs match. Checkpoint artifact transfer is best effort and requires sufficient storage/time.
5. First build: no precompiled PSO archive (GPU none); keep resolution native scale 1.0. Build report and IPA in Actions. Device testing is required before game-specific optimization/repack.

Source reference: https://github.com/seedds/nxnative/tree/924c55ab992f435b337d79b06f4272b6b472cb35/dm/games/0400A58024718000

Mac compiler parallelism is selected from actual CPU count and RAM. The first run used J=1 and DMSH_PROCS=2; this revision separates Mac scheduling from Linux and logs CPU, available RAM, swap and rolling shader rate. On sustained memory pressure or worker OOM it retries with a smaller pool using the same native cache. The 265-minute absolute deadline remains unchanged.

Distributed Metal build: four standard Mac jobs compile disjoint base-key partitions with upstream dependency expansion. Only their native CAS is published, then the final Mac job merges content-addressed entries and runs the original full shader build, preserving full validation and all shader outputs. Every job has the original bounded budget; no Linux stage is rerun. The previous single-run cache is not available before its checkpoint publishes. Shard artifacts are retained seven days. Cross-run cache reuse is validated by the compiler's native keys; first distributed run is not yet proven.
