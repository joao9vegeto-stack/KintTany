# SSSS2iOS integrated runtime + STL

Validated source: 7d534bfa568b7a55554986543fbca9e75c3483bf, run 52367937481. The same ordered patch series now runs in both Linux and macOS IPA jobs. Linux checks at least 435 ABI checks, 364 registered slots, 6 data slots and at most 114 missing slots. Mac startup smoke and same-run Linux success are required before packaging/upload. Mac and Linux may acquire runners concurrently. No recompile of original AOT objects; existing private archive and reserved pending Drive destination reused. No claim of gameplay, full locale semantics, or complete C++ ABI until real execution. No authentication substitution.

The integrated regression floor is enforced in a separate workflow step using the actual JSON audit reports. The original audit source is kept byte-for-byte identical to the successful laboratory so its pinned patch anchors remain valid. This is not a relaxation of any publication gate.
