#!/usr/bin/env python3
"""Build 70: push constants descriptors, immutable exact resolve bindings."""
import argparse
from pathlib import Path
import subprocess
EDITS = [
    ("src/graphics/vulkan/command_processor.cpp", "REXCVAR_DEFINE_BOOL(vulkan_push_constants_descriptors, false, \"GPU/Vulkan\",", "// Wolverine iOS: prefer the native push descriptor implementation for\n// rapidly changing constants; the backend still checks extension support.\n#if REX_PLATFORM_IOS\n#define WOLVERINE_PUSH_DESCRIPTORS_DEFAULT true\n#else\n#define WOLVERINE_PUSH_DESCRIPTORS_DEFAULT false\n#endif\nREXCVAR_DEFINE_BOOL(vulkan_push_constants_descriptors, WOLVERINE_PUSH_DESCRIPTORS_DEFAULT, \"GPU/Vulkan\","),
    ("src/graphics/vulkan/command_processor.cpp", "                    \"constants change (requires driver support; applied at startup)\");", "                    \"constants change (requires driver support; applied at startup)\")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n#undef WOLVERINE_PUSH_DESCRIPTORS_DEFAULT"),
    ("include/rex/graphics/vulkan/render_target_cache.h", "  VkPipelineLayout resolve_copy_pipeline_layout_ = VK_NULL_HANDLE;", "  // Immutable, exact binding reuse within a live submission only.\n  // The original allocator owns and retires every descriptor by guest frame.\n  struct WolverineResolveBinding {\n    uint64_t submission = UINT64_MAX;\n    uint64_t frame = UINT64_MAX;\n    VkBuffer buffer = VK_NULL_HANDLE;\n    VkDeviceSize offset = 0;\n    VkDeviceSize range = 0;\n    VkDescriptorSet set = VK_NULL_HANDLE;\n  };\n  std::array<WolverineResolveBinding, 128> wolverine_resolve_bindings_{};\n  VkPipelineLayout resolve_copy_pipeline_layout_ = VK_NULL_HANDLE;"),
    ("src/graphics/vulkan/render_target_cache.cpp", "        VkDescriptorSet descriptor_set_dest = command_processor_.AllocateSingleTransientDescriptor(\n            VulkanCommandProcessor::SingleTransientDescriptorLayout ::kStorageBufferCompute);\n        if (descriptor_set_dest != VK_NULL_HANDLE) {\n          // Write the destination descriptor.\n          VkDescriptorBufferInfo write_descriptor_set_dest_buffer_info;\n          write_descriptor_set_dest_buffer_info.buffer = draw_resolution_scaled\n                                                             ? texture_cache.scaled_resolve_buffer()\n                                                             : shared_memory.buffer();\n          write_descriptor_set_dest_buffer_info.offset = copy_dest_base;\n          write_descriptor_set_dest_buffer_info.range = copy_dest_range_length;\n          VkWriteDescriptorSet write_descriptor_set_dest;", "        // Reuse only an already-written immutable descriptor with identical\n        // buffer, offset, range, frame and submission. No changes to the\n        // shader, storage range, hazards, resolves, or guest memory.\n        VkDescriptorBufferInfo write_descriptor_set_dest_buffer_info;\n        write_descriptor_set_dest_buffer_info.buffer = draw_resolution_scaled\n                                                           ? texture_cache.scaled_resolve_buffer()\n                                                           : shared_memory.buffer();\n        write_descriptor_set_dest_buffer_info.offset = copy_dest_base;\n        write_descriptor_set_dest_buffer_info.range = copy_dest_range_length;\n        WolverineResolveBinding* cached_binding = nullptr;\n        VkDescriptorSet descriptor_set_dest = VK_NULL_HANDLE;\n#if REX_PLATFORM_IOS\n        const uint64_t binding_submission = command_processor_.GetCurrentSubmission();\n        const uint64_t binding_frame = command_processor_.GetCurrentFrame();\n        if (!draw_resolution_scaled) {\n          const uint64_t hash = (uint64_t(copy_dest_base) >> 8) * UINT64_C(0x9E3779B185EBCA87) ^\n                                (uint64_t(copy_dest_range_length) >> 8) * UINT64_C(0xC2B2AE3D27D4EB4F);\n          // Fold high bits so aligned ranges do not all land in one slot.\n          cached_binding = &wolverine_resolve_bindings_[\n              (hash ^ (hash >> 32)) & (wolverine_resolve_bindings_.size() - 1)];\n          if (cached_binding->submission == binding_submission &&\n              cached_binding->frame == binding_frame &&\n              cached_binding->buffer == write_descriptor_set_dest_buffer_info.buffer &&\n              cached_binding->offset == copy_dest_base &&\n              cached_binding->range == copy_dest_range_length) {\n            descriptor_set_dest = cached_binding->set;\n          }\n        }\n#endif\n        const bool binding_reused = descriptor_set_dest != VK_NULL_HANDLE;\n        if (!binding_reused)\n          descriptor_set_dest = command_processor_.AllocateSingleTransientDescriptor(\n              VulkanCommandProcessor::SingleTransientDescriptorLayout ::kStorageBufferCompute);\n        if (descriptor_set_dest != VK_NULL_HANDLE) {\n          if (!binding_reused) {\n          VkWriteDescriptorSet write_descriptor_set_dest;"),
    ("src/graphics/vulkan/render_target_cache.cpp", "          dfn.vkUpdateDescriptorSets(device, 1, &write_descriptor_set_dest, 0, nullptr);\n\n          // Submit the resolve.", "          dfn.vkUpdateDescriptorSets(device, 1, &write_descriptor_set_dest, 0, nullptr);\n#if REX_PLATFORM_IOS\n          if (cached_binding) {\n            *cached_binding = {binding_submission, binding_frame,\n                               write_descriptor_set_dest_buffer_info.buffer,\n                               copy_dest_base, copy_dest_range_length, descriptor_set_dest};\n          }\n#endif\n          }\n          // Submit the resolve."),
]
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--sdk",required=True,type=Path)
    args=ap.parse_args()
    root=args.sdk.resolve()
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],text=True).strip()!="68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("unexpected SDK revision")
    files={p:(root/p).read_text(encoding="utf-8") for p,_,_ in EDITS}
    def apply():
        for p,old,new in EDITS:
            if files[p].count(new)==1: continue
            if files[p].count(old)!=1: raise RuntimeError(f"{p}: Build70 anchor mismatch: {old[:100]}")
            files[p]=files[p].replace(old,new,1)
    apply()
    first=files.copy()
    apply()
    if files!=first: raise RuntimeError("Build70 reapply mismatch")
    for p,s in files.items(): (root/p).write_text(s,encoding="utf-8")
    print("Wolverine native constant push descriptors and exact immutable resolve binding cache applied")
if __name__=="__main__":
    main()
