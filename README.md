# Prag2iOS

Derived from HookLink2iOS; dedicated PRAGMATA v196608 profile from nxnative, with Requiem's four-shard Metal workflow. iOS 26, separate RomFS, pt-BR, stock render scale, upstream settings and deferred launcher boot. No workflow until validated prag/handoff.json is committed. A 40 GiB virtual address reservation requires extended virtual addressing in the actual device signature. No gameplay validation yet. Use only game data you are authorized to use.

The upstream launcher controls are retained, conditional on actual game fixups. HookLink's physical A/B and X/Y option is adapted to the current native pad-map API; other HookLink-specific runtime patches are not blindly imported. The build explicitly requests both memory entitlements; re-signing must preserve them with a valid provisioning profile. Four Metal shards are unconditional for every validated map (at least four distinct keys).
