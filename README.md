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
