#!/usr/bin/env python3
"""Port the upstream Vulkan transfer-pass fix to the pinned ReXGlue SDK."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

SDK_COMMIT = "68d11470a0500f6b15f7426d90999ee73aba7b6c"

FIRST_PASS = """void VulkanCommandProcessor::SubmitBarriersAndEnterRenderTargetCacheRenderPass(
    VkRenderPass render_pass, const VulkanRenderTargetCache::Framebuffer* framebuffer) {"""
SECOND_PASS = """void VulkanCommandProcessor::SubmitBarriersAndEnterRenderTargetCacheRenderPass(
    VkRenderPass render_pass, const VulkanRenderTargetCache::Framebuffer* framebuffer,
    VkImageView transfer_dest_view, bool transfer_dest_is_depth) {"""
END_PASS = "void VulkanCommandProcessor::EndRenderPass() {"

OLD_DYNAMIC_GUARD = """    if (in_render_pass_ && current_framebuffer_ == framebuffer &&
        current_render_pass_ == VK_NULL_HANDLE) {
      return;
    }"""
DRAW_DYNAMIC_GUARD = """    if (in_render_pass_ && current_framebuffer_ == framebuffer &&
        current_render_pass_ == VK_NULL_HANDLE &&
        current_transfer_dest_view_ == VK_NULL_HANDLE) {
      return;
    }"""
TRANSFER_DYNAMIC_GUARD = """    if (in_render_pass_ && current_framebuffer_ == framebuffer &&
        current_render_pass_ == VK_NULL_HANDLE &&
        current_transfer_dest_view_ == transfer_dest_view) {
      return;
    }"""


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise RuntimeError(f"{label} anchor differs; expected once, found {count}")
    return source.replace(old, new, 1)


def patch_scope(
    source: str, start_marker: str, end_marker: str, old: str, new: str, label: str
) -> str:
    start = source.find(start_marker)
    if start < 0:
        raise RuntimeError(f"{label}: start anchor missing")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise RuntimeError(f"{label}: end anchor missing")
    scope = source[start:end]
    patched = replace_once(scope, old, new, label)
    return source[:start] + patched + source[end:]


def patch_sdk(sdk: Path) -> None:
    commit = subprocess.check_output(
        ["git", "-C", str(sdk), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != SDK_COMMIT:
        raise RuntimeError(f"SDK revision must be {SDK_COMMIT}; got {commit}")

    source_path = sdk / "src/graphics/vulkan/command_processor.cpp"
    source = source_path.read_text(encoding="utf-8")
    source = patch_scope(
        source,
        FIRST_PASS,
        SECOND_PASS,
        OLD_DYNAMIC_GUARD,
        DRAW_DYNAMIC_GUARD,
        "draw-pass dynamic-rendering guard",
    )
    source = patch_scope(
        source,
        SECOND_PASS,
        END_PASS,
        OLD_DYNAMIC_GUARD,
        TRANSFER_DYNAMIC_GUARD,
        "transfer-pass dynamic-rendering guard",
    )
    source = patch_scope(
        source,
        FIRST_PASS,
        SECOND_PASS,
        "  current_framebuffer_ = framebuffer;",
        """  current_framebuffer_ = framebuffer;
  current_transfer_dest_view_ = VK_NULL_HANDLE;""",
        "draw-pass transfer-view state",
    )
    source = patch_scope(
        source,
        SECOND_PASS,
        END_PASS,
        "  current_framebuffer_ = framebuffer;",
        """  current_framebuffer_ = framebuffer;
  current_transfer_dest_view_ = transfer_dest_view;""",
        "transfer-pass destination state",
    )
    source = patch_scope(
        source,
        END_PASS,
        "VkDescriptorSet VulkanCommandProcessor::AllocateSingleTransientDescriptor(",
        """  current_framebuffer_ = nullptr;
  in_render_pass_ = false;""",
        """  current_framebuffer_ = nullptr;
  current_transfer_dest_view_ = VK_NULL_HANDLE;
  in_render_pass_ = false;""",
        "end-pass state reset",
    )
    source = patch_scope(
        source,
        "bool VulkanCommandProcessor::BeginSubmission(bool is_guest_command) {",
        "    primitive_processor_->BeginSubmission();",
        """    current_framebuffer_ = nullptr;
    in_render_pass_ = false;""",
        """    current_framebuffer_ = nullptr;
    current_transfer_dest_view_ = VK_NULL_HANDLE;
    in_render_pass_ = false;""",
        "submission state reset",
    )
    source_path.write_text(source, encoding="utf-8", newline="")

    header_path = sdk / "include/rex/graphics/vulkan/command_processor.h"
    header = header_path.read_text(encoding="utf-8")
    header = replace_once(
        header,
        """  const VulkanRenderTargetCache::Framebuffer* current_framebuffer_;
  bool in_render_pass_ = false;""",
        """  const VulkanRenderTargetCache::Framebuffer* current_framebuffer_;
  // Transfer and draw passes can share a framebuffer but need separate state.
  VkImageView current_transfer_dest_view_ = VK_NULL_HANDLE;
  bool in_render_pass_ = false;""",
        "Vulkan transfer-pass state",
    )
    header_path.write_text(header, encoding="utf-8", newline="")


def patch_ios_guest_protection(sdk: Path) -> None:
    # Xbox 360 has 4 KB physical pages, but recent iPhones have 16 KB
    # host pages. An individual guest page protection cannot be represented
    # by mprotect. The old SDK treated that as a fatal protection failure and
    # left guest metadata stale, causing thousands of repeated write faults.
    # Preserve the guest-page permissions in the heap table and let the
    # existing host-page write-fault recovery handle any actual host fault.
    source_path = sdk / "src/system/xmemory.cpp"
    original = source_path.read_text(encoding="utf-8")
    source = replace_once(
        original,
        """  } else {
    REXSYS_WARN("BaseHeap::Protect: ignoring request as not 4k page aligned");
    return false;
  }

  // Perform table change.""",
        """  } else {
#if REX_PLATFORM_IOS
    if (page_size_ == 4096 && rex::memory::page_size() > page_size_) {
      // iOS host pages cannot express separate guest 4 KB protections.
      // No host mprotect for this subpage request: record guest metadata
      // below, without widening protections over adjacent guest pages.
      if (old_protect) {
        *old_protect = page_table_[start_page_number].current_protect;
      }
      static thread_local bool informed = false;
      if (!informed) {
        informed = true;
        REXSYS_INFO("BaseHeap::Protect: using guest-only subpage permissions "
                    "on iOS (host page={} guest page={})",
                    rex::memory::page_size(), page_size_);
      }
    } else {
      REXSYS_WARN("BaseHeap::Protect: host page alignment mismatch");
      return false;
    }
#else
    REXSYS_WARN("BaseHeap::Protect: ignoring request as not 4k page aligned");
    return false;
#endif
  }

  // Perform table change.""",
        "iOS 4 KB guest-page protection",
    )
    # Preserve the recovery path; only bound per-page diagnostic formatting.
    # Build 39 recovered 1178 distinct guest pages in a healthy play session.
    source = replace_once(
        source,
        """      if (rex::memory::Protect(reinterpret_cast<void*>(page_base), host_page_size,
                               rex::memory::PageAccess::kReadWrite, nullptr)) {
        REXSYS_WARN(
            "Recovered stale physical page protection for guest {:08X} (host {:016X}, "
            "guest_protect {:08X})",
            virtual_address, static_cast<uint64_t>(page_base), guest_protect);
        return true;
      }""",
        """      if (rex::memory::Protect(reinterpret_cast<void*>(page_base), host_page_size,
                               rex::memory::PageAccess::kReadWrite, nullptr)) {
#if REX_PLATFORM_IOS
        static thread_local uint32_t recovery_count = 0;
        ++recovery_count;
        if (recovery_count <= 8 || (recovery_count % 256) == 0) {
          REXSYS_WARN(
              "Recovered physical page guest {:08X} (host {:016X}; "
              "guest_protect {:08X}; thread recoveries={})",
              virtual_address, static_cast<uint64_t>(page_base),
              guest_protect, recovery_count);
        }
#else
        REXSYS_WARN(
            "Recovered stale physical page protection for guest {:08X} (host {:016X}, "
            "guest_protect {:08X})",
            virtual_address, static_cast<uint64_t>(page_base), guest_protect);
#endif
        return true;
      }""",
        "iOS bounded page recovery logging",
    )
    if source != original:
        source_path.write_text(source, encoding="utf-8", newline="")


def patch_spirv_tfetch_exponent(sdk: Path) -> None:
    # ReXGlue SDK #456: texture exp_adjust is in fetch constant word 3,
    # bits 13-18, NOT word 4 (LOD bias/gradient). The pinned Vulkan SPIR-V
    # translator incorrectly used word 4, producing dark/green/wrongly lit
    # UE3 textures on MoltenVK. Implement the reviewed Xenia Canary fix.
    p = sdk / "src/graphics/pipeline/shader/spirv_translator_fetch.cpp"
    original = p.read_text(encoding="utf-8")
    load_word3 = """        // XOWUE2iOS: load the actual texture exponent adjustment from word 3.
        id_vector_temp_.clear();
        id_vector_temp_.push_back(const_int_0_);
        id_vector_temp_.push_back(
            builder_->makeIntConstant(int((fetch_constant_word_0_index + 3) >> 2)));
        id_vector_temp_.push_back(
            builder_->makeIntConstant(int((fetch_constant_word_0_index + 3) & 3)));
        spv::Id fetch_constant_word_3_signed = builder_->createUnaryOp(
            spv::OpBitcast, type_int_,
            builder_->createLoad(
                builder_->createAccessChain(spv::StorageClassUniform,
                                            uniform_fetch_constants_,
                                            id_vector_temp_),
                spv::NoPrecision));

"""
    source = replace_once(
        original,
        """        spv::Id fetch_constant_word_4_signed =
            builder_->createUnaryOp(spv::OpBitcast, type_int_, fetch_constant_word_4);

""",
        """        spv::Id fetch_constant_word_4_signed =
            builder_->createUnaryOp(spv::OpBitcast, type_int_, fetch_constant_word_4);

""" + load_word3,
        "Vulkan tfetch exponent word-3 load",
    )
    source = replace_once(
        source,
        """        // Apply the exponent bias from the bits 13:18 of the fetch constant
        // word 4.
        spv::Id result_exponent_bias = builder_->createBinBuiltinCall(
            type_float_, ext_inst_glsl_std_450_, GLSLstd450Ldexp, const_float_1_,
            builder_->createTriOp(spv::OpBitFieldSExtract, type_int_, fetch_constant_word_4_signed,
                                  builder_->makeUintConstant(13), builder_->makeUintConstant(6)));""",
        """        // Apply the exponent bias from bits 13:18 of word 3, as defined
        // by xe_gpu_texture_fetch_t. Word 4 carries LOD bias, not exp_adjust.
        spv::Id result_exponent_bias = builder_->createBinBuiltinCall(
            type_float_, ext_inst_glsl_std_450_, GLSLstd450Ldexp, const_float_1_,
            builder_->createTriOp(spv::OpBitFieldSExtract, type_int_, fetch_constant_word_3_signed,
                                  builder_->makeUintConstant(13), builder_->makeUintConstant(6)));""",
        "Vulkan tfetch exponent word-3 source",
    )
    if source != original:
        p.write_text(source, encoding="utf-8", newline="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    args = parser.parse_args()
    patch_sdk(args.sdk.resolve())
    patch_ios_guest_protection(args.sdk.resolve())
    patch_spirv_tfetch_exponent(args.sdk.resolve())
    print("Ported Vulkan transfer fix + iOS 4KB protections + correct SPIR-V tfetch exponent")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
