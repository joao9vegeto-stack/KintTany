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
        "  current_framebuffer_ = framebuffer;\n  current_transfer_dest_view_ = VK_NULL_HANDLE;",
        "draw-pass transfer-view state",
    )
    source = patch_scope(
        source,
        SECOND_PASS,
        END_PASS,
        "  current_framebuffer_ = framebuffer;",
        "  current_framebuffer_ = framebuffer;\n  current_transfer_dest_view_ = transfer_dest_view;",
        "transfer-pass destination state",
    )
    source = patch_scope(
        source,
        END_PASS,
        "VkDescriptorSet VulkanCommandProcessor::AllocateSingleTransientDescriptor(",
        "  current_framebuffer_ = nullptr;\n  in_render_pass_ = false;",
        "  current_framebuffer_ = nullptr;\n  current_transfer_dest_view_ = VK_NULL_HANDLE;\n  in_render_pass_ = false;",
        "end-pass state reset",
    )
    source = patch_scope(
        source,
        "bool VulkanCommandProcessor::BeginSubmission(bool is_guest_command) {",
        "    primitive_processor_->BeginSubmission();",
        "    current_framebuffer_ = nullptr;\n    in_render_pass_ = false;",
        "    current_framebuffer_ = nullptr;\n    current_transfer_dest_view_ = VK_NULL_HANDLE;\n    in_render_pass_ = false;",
        "submission state reset",
    )
    source_path.write_text(source, encoding="utf-8", newline="")

    header_path = sdk / "include/rex/graphics/vulkan/command_processor.h"
    header = header_path.read_text(encoding="utf-8")
    header = replace_once(
        header,
        "  const VulkanRenderTargetCache::Framebuffer* current_framebuffer_;\n  bool in_render_pass_ = false;",
        "  const VulkanRenderTargetCache::Framebuffer* current_framebuffer_;\n"
        "  // Transfer and draw passes can share a framebuffer but need separate state.\n"
        "  VkImageView current_transfer_dest_view_ = VK_NULL_HANDLE;\n"
        "  bool in_render_pass_ = false;",
        "Vulkan transfer-pass state",
    )
    header_path.write_text(header, encoding="utf-8", newline="")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sdk", type=Path, required=True)
    args = parser.parse_args()
    patch_sdk(args.sdk.resolve())
    print("Ported ReXGlue 902c0a4 Vulkan transfer-pass fix to pinned iOS SDK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
