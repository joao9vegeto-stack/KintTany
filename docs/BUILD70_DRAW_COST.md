# Build 70 — exact descriptor cost, 60 Hz presentation

Build 69 device evidence (XOWUE2iOS 20261203-043345):
- Thermal state 1, requested/effective cap 60; both cadence windows 32.58 and 47.09 ms (30.69 and 21.24 FPS); 934.59 ms max, 16 hitches >=100ms in second window, 1% low 1.69 FPS.
- 30s CP: 382313 draws, 30002 resolves, 9242ms draw work, 15491ms batches, 836 swaps, 5.8ms refresh per swap. No CPU/GPU attribution of all stalls.
- 633 cached pipelines preloaded in 654ms, 42,511,094-byte MoltenVK cache; VK_KHR_push_descriptor advertised.
- FSR native: source 1280x720, two passes each 2144x1206. User's saved explicit selection is preserved.
- Deferred clears and pass upload batching enabled, other experimental draw/texture caches disabled.

Changes:
1. Prefer pinned SDK's VK_KHR_push_descriptor path for guest constant descriptors on iOS. Extension detection remains in backend; otherwise original transient descriptor path. Advanced UI toggle persists, safe mode disables. No changes to texture descriptor identity, shader values, or draw omission.
2. Bounded 128-slot exact immutable storage-buffer descriptor cache for unscaled resolves. Key requires same VkBuffer, offset, range, frame and submission; a collision is a miss. Every new descriptor uses existing allocator and retirement; publish only after update. Scaled resolves unchanged. No resolve, barrier or shader skipped; no range expansion. Avoids repeated allocation and vkUpdateDescriptorSets where identical binding recurs. Must validate hit rate and graphics on device; no predicted FPS.
3. At >30 FPS bypass added CADisplayLink coalescing gate, returning to direct SDL paint requests; maintain <=30 path and existing thermal rules. This removes additional scheduling hop, not proof that it caused hitches.

Khronos: https://docs.vulkan.org/samples/latest/samples/extensions/push_descriptors/README.html ; https://docs.vulkan.org/samples/latest/samples/performance/descriptor_management/README.html ; https://docs.vulkan.org/guide/latest/tile_based_rendering_best_practices.html . Pinned SDK 68d11470. Verify actual device before claiming performance.
