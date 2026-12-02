#!/usr/bin/env python3
"""Dependency-checked shared-memory upload batching for the pinned Vulkan SDK."""
import argparse
from pathlib import Path
import subprocess

EDITS = [
    ("include/rex/graphics/shared_memory.h", "#include <rex/memory.h>", "#include <rex/memory.h>\n#include <rex/graphics/wolverine_pass_access.h>", 1),
    ("include/rex/graphics/shared_memory.h", "  bool RequestRange(uint32_t start, uint32_t length);", "  bool RequestRange(uint32_t start, uint32_t length);\n  wolverine::PassAccess& WolverinePassAccess() { return wolverine_pass_access_; }\n  void WolverineNoteRead(uint32_t start,uint32_t length) {\n    if (!length || start >= kBufferSize || length > kBufferSize-start) return;\n    const uint32_t mask=(uint32_t(1)<<page_size_log2_)-1;\n    const uint32_t first=start&~mask;\n    const uint32_t end=uint32_t((uint64_t(start)+length+mask)&~uint64_t(mask));\n    wolverine_pass_access_.Read(first,end-first);\n  }\n  struct WolverineReadScope {\n    SharedMemory& owner;\n    const std::pair<uint32_t,uint32_t>* ranges;\n    size_t count;\n    ~WolverineReadScope() {\n      for(size_t i=0;ranges && i<count;++i)\n        owner.WolverineNoteRead(ranges[i].first,ranges[i].second);\n    }\n  };", 1),
    ("include/rex/graphics/shared_memory.h", "  std::vector<std::pair<uint32_t, uint32_t>> upload_ranges_;", "  std::vector<std::pair<uint32_t, uint32_t>> upload_ranges_;\n  wolverine::PassAccess wolverine_pass_access_;", 1),
    ("src/graphics/shared_memory.cpp", "bool SharedMemory::RequestRanges(const std::pair<uint32_t, uint32_t>* ranges, size_t count) {", "bool SharedMemory::RequestRanges(const std::pair<uint32_t, uint32_t>* ranges, size_t count) {\n  WolverineReadScope wolverine_scope{*this,ranges,count};", 1),
    ("src/graphics/shared_memory.cpp", "bool SharedMemory::RequestRange(uint32_t start, uint32_t length) {", "bool SharedMemory::RequestRange(uint32_t start, uint32_t length) {\n  const std::pair<uint32_t,uint32_t> wolverine_range{start,length};\n  WolverineReadScope wolverine_scope{*this,&wolverine_range,1};", 1),
    ("src/graphics/shared_memory.cpp", "void SharedMemory::RangeWrittenByGpu(uint32_t start, uint32_t length) {", "void SharedMemory::RangeWrittenByGpu(uint32_t start, uint32_t length) {\n  wolverine_pass_access_.UnknownWrite();", 1),
    ("include/rex/graphics/vulkan/deferred_command_buffer.h", "  void Execute(VkCommandBuffer command_buffer);", "  void Execute(VkCommandBuffer command_buffer);\n\n  // Upload commands are collected separately and inserted just before the\n  // ordinary render pass in one operation, with a single barrier pair.\n  void WolverineBeginUploadPass() {\n    assert_true(wolverine_upload_commands_.empty());\n    wolverine_upload_at_=command_stream_.size();\n  }\n  size_t WolverineUploadTail() const { return command_stream_.size(); }\n  bool WolverineUploadBatchOpen() const { return !wolverine_upload_commands_.empty(); }\n  void WolverineTakeUploads(size_t from,VkBuffer buffer) {\n    assert_true(wolverine_upload_at_!=SIZE_MAX && from>=wolverine_upload_at_);\n    wolverine_upload_buffer_=buffer;\n    wolverine_upload_commands_.insert(wolverine_upload_commands_.end(),\n        command_stream_.begin()+from,command_stream_.end());\n    command_stream_.resize(from);\n  }\n  void WolverineFlushUploads() {\n    if (!wolverine_upload_commands_.empty()) {\n      VkBufferMemoryBarrier barrier{};\n      barrier.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER;\n      barrier.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;\n      barrier.dstAccessMask=VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT;\n      barrier.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;\n      barrier.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;\n      barrier.buffer=wolverine_upload_buffer_;\n      barrier.size=VK_WHOLE_SIZE;\n      const size_t tail=command_stream_.size();\n      CmdVkPipelineBarrier(VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,\n                           0,0,nullptr,1,&barrier,0,nullptr);\n      WolverineTakeUploads(tail,wolverine_upload_buffer_);\n      command_stream_.insert(command_stream_.begin()+wolverine_upload_at_,\n          wolverine_upload_commands_.begin(),wolverine_upload_commands_.end());\n      wolverine_upload_commands_.clear();\n    }\n    wolverine_upload_at_=SIZE_MAX;\n    wolverine_upload_buffer_=VK_NULL_HANDLE;\n  }", 1),
    ("include/rex/graphics/vulkan/deferred_command_buffer.h", "  std::vector<uintmax_t> command_stream_;", "  std::vector<uintmax_t> command_stream_;\n  std::vector<uintmax_t> wolverine_upload_commands_;\n  size_t wolverine_upload_at_=SIZE_MAX;\n  VkBuffer wolverine_upload_buffer_=VK_NULL_HANDLE;", 1),
    ("src/graphics/vulkan/deferred_command_buffer.cpp", "void DeferredCommandBuffer::Reset() {", "void DeferredCommandBuffer::Reset() {\n  wolverine_upload_commands_.clear();\n  wolverine_upload_at_=SIZE_MAX;\n  wolverine_upload_buffer_=VK_NULL_HANDLE;", 1),
    ("src/graphics/vulkan/deferred_command_buffer.cpp", "void DeferredCommandBuffer::Execute(VkCommandBuffer command_buffer) {", "void DeferredCommandBuffer::Execute(VkCommandBuffer command_buffer) {\n  WolverineFlushUploads();", 1),
    ("include/rex/graphics/vulkan/command_processor.h", "  bool submission_open() const { return submission_open_; }", "  bool submission_open() const { return submission_open_; }\n  bool WolverineCanBatchPassUploads() const {\n    return in_render_pass_ && !active_occlusion_query_.valid &&\n        pending_barriers_.empty() && !current_pending_barrier_.src_stage_mask &&\n        !current_pending_barrier_.dst_stage_mask;\n  }", 1),
    ("src/graphics/vulkan/command_processor.cpp", "bool VulkanCommandProcessor::IssueDraw(xenos::PrimitiveType prim_type, uint32_t index_count,", "REXCVAR_DEFINE_BOOL(xowue2ios_batch_pass_uploads, false, \"GPU/Vulkan\",\n                    \"Experimental dependency-checked shared upload batching per render pass\")\n    .lifecycle(rex::cvar::Lifecycle::kRequiresRestart);\n\nbool VulkanCommandProcessor::IssueDraw(xenos::PrimitiveType prim_type, uint32_t index_count,", 1),
    ("src/graphics/vulkan/command_processor.cpp", "                                       bool major_mode_explicit) {\n#if XE_GPU_FINE_GRAINED_DRAW_SCOPES", "                                       bool major_mode_explicit) {\n  struct WolverineDrawScope {\n    SharedMemory* memory;\n    ~WolverineDrawScope() { if(memory) memory->WolverinePassAccess().EndDraw(); }\n  } wolverine_draw_scope{shared_memory_.get()};\n  if (wolverine_draw_scope.memory)\n    wolverine_draw_scope.memory->WolverinePassAccess().BeginDraw(\n        REXCVAR_GET(xowue2ios_batch_pass_uploads));\n#if XE_GPU_FINE_GRAINED_DRAW_SCOPES", 1),
    ("src/graphics/vulkan/command_processor.cpp", "  if (in_render_pass_) {\n    if (use_dynamic_rendering) {\n      deferred_command_buffer_.CmdVkEndRendering();", "  if (in_render_pass_) {\n    deferred_command_buffer_.WolverineFlushUploads();\n    if(shared_memory_) shared_memory_->WolverinePassAccess().EndPass();\n    if (use_dynamic_rendering) {\n      deferred_command_buffer_.CmdVkEndRendering();", 2),
    ("src/graphics/vulkan/command_processor.cpp", "\n  if (use_dynamic_rendering) {\n    VkRenderingAttachmentInfo color_attachments", "  deferred_command_buffer_.WolverineBeginUploadPass();\n  if(shared_memory_) shared_memory_->WolverinePassAccess().BeginPass(true);\n\n  if (use_dynamic_rendering) {\n    VkRenderingAttachmentInfo color_attachments", 1),
    ("src/graphics/vulkan/command_processor.cpp", "\n  if (use_dynamic_rendering) {\n    VkRenderingAttachmentInfo color_attachment =", "  if(shared_memory_) shared_memory_->WolverinePassAccess().BeginPass(false);\n\n  if (use_dynamic_rendering) {\n    VkRenderingAttachmentInfo color_attachment =", 1),
    ("src/graphics/vulkan/command_processor.cpp", "void VulkanCommandProcessor::EndRenderPass() {\n  assert_true(submission_open_);", "void VulkanCommandProcessor::EndRenderPass() {\n  assert_true(submission_open_);\n  deferred_command_buffer_.WolverineFlushUploads();\n  if(shared_memory_) shared_memory_->WolverinePassAccess().EndPass();", 1),
    ("src/graphics/vulkan/shared_memory.cpp", "  Use(Usage::kTransferDestination,\n      std::make_pair(upload_page_ranges.front().first << page_size_log2(),\n                     (upload_page_ranges.back().first + upload_page_ranges.back().second -\n                      upload_page_ranges.front().first)\n                         << page_size_log2()));\n  command_processor_.SubmitBarriers(true);\n  DeferredCommandBuffer& command_buffer = command_processor_.deferred_command_buffer();", "  DeferredCommandBuffer& command_buffer = command_processor_.deferred_command_buffer();\n  const uint32_t first=upload_page_ranges.front().first<<page_size_log2();\n  const uint32_t bytes=(upload_page_ranges.back().first+upload_page_ranges.back().second-\n      upload_page_ranges.front().first)<<page_size_log2();\n  // Reject unknown accesses, writes, overlapping earlier reads, pending\n  // barriers and queries. Never hoist an upload into a transfer render pass.\n  const bool batch=last_usage_==Usage::kRead && !last_written_range_.second &&\n      command_processor_.WolverineCanBatchPassUploads() &&\n      WolverinePassAccess().CanUpload(first,bytes);\n  const size_t batch_tail=command_buffer.WolverineUploadTail();\n  const bool first_batch=batch && !command_buffer.WolverineUploadBatchOpen();\n  if (batch) {\n    if (first_batch) {\n      VkBufferMemoryBarrier barrier{};\n      barrier.sType=VK_STRUCTURE_TYPE_BUFFER_MEMORY_BARRIER;\n      barrier.srcAccessMask=VK_ACCESS_MEMORY_READ_BIT|VK_ACCESS_MEMORY_WRITE_BIT;\n      barrier.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;\n      barrier.srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;\n      barrier.dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED;\n      barrier.buffer=buffer_;\n      barrier.size=VK_WHOLE_SIZE;\n      command_buffer.CmdVkPipelineBarrier(VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,\n          VK_PIPELINE_STAGE_TRANSFER_BIT,0,0,nullptr,1,&barrier,0,nullptr);\n    }\n  } else {\n    Use(Usage::kTransferDestination,std::make_pair(first,bytes));\n    command_processor_.SubmitBarriers(true);\n  }", 1),
    ("src/graphics/vulkan/shared_memory.cpp", "  return successful;\n}\n\nvoid VulkanSharedMemory::GetUsageMasks", "  if(batch) command_buffer.WolverineTakeUploads(batch_tail,buffer_);\n  static uint64_t batched=0, ordinary=0, blocks=0, batched_bytes=0;\n  if(batch) { ++batched;blocks+=first_batch;batched_bytes+=bytes; }\n  else ++ordinary;\n  if(batched+ordinary>=8192) {\n    REXGPU_INFO(\"Wolverine pass uploads: batched={} ordinary={} blocks={} logical_bytes={}\",\n        batched,ordinary,blocks,batched_bytes);\n    batched=ordinary=blocks=batched_bytes=0;\n  }\n  return successful;\n}\n\nvoid VulkanSharedMemory::GetUsageMasks", 1),
]

def check_transfer_fix_compatibility():
    """Ensure both stock and earlier transfer-view patches remain supported."""
    prefix = ("  current_render_pass_ = use_dynamic_rendering ? VK_NULL_HANDLE : render_pass;\n"
              "  current_framebuffer_ = framebuffer;\n")
    candidates = [e for e in EDITS if e[0] == "src/graphics/vulkan/command_processor.cpp"
                  and "VkRenderingAttachmentInfo color_attachment" in e[1]]
    if len(candidates) != 2:
        raise RuntimeError("expected both render-pass entry anchors")
    for _, old, new, count in candidates:
        assignment = ("  current_transfer_dest_view_ = VK_NULL_HANDLE;\n"
                      if "color_attachments" in old else
                      "  current_transfer_dest_view_ = transfer_dest_view;\n")
        for state in ("", assignment):
            fixture = prefix + state + old
            if fixture.count(old) != count:
                raise RuntimeError("render-pass regression fixture mismatch")
            result = fixture.replace(old, new)
            if not result.startswith(prefix + state) or result.count(new) != count:
                raise RuntimeError("render-pass state was not preserved")


def main():
    check_transfer_fix_compatibility()
    ap=argparse.ArgumentParser()
    ap.add_argument("--sdk",required=True,type=Path)
    ap.add_argument("--check-only",action="store_true")
    args=ap.parse_args()
    sdk=args.sdk.resolve()
    if subprocess.check_output(["git","-C",str(sdk),"rev-parse","HEAD"],text=True).strip()!="68d11470a0500f6b15f7426d90999ee73aba7b6c":
        raise RuntimeError("unexpected SDK revision")
    files={p:(sdk/p).read_text(encoding="utf-8") for p,_,_,_ in EDITS}
    def apply():
        for p,old,new,count in EDITS:
            if files[p].count(new)==count:
                continue
            if files[p].count(old)!=count:
                raise RuntimeError(f"{p}: upload batch anchor count {files[p].count(old)} != {count}: {old[:80]}")
            files[p]=files[p].replace(old,new)
    apply()
    first=files.copy()
    apply()
    if files!=first: raise RuntimeError("upload batch reapply changed source")
    if not args.check_only:
        for p,s in files.items(): (sdk/p).write_text(s,encoding="utf-8")
        h=Path(__file__).resolve().parents[1]/"src/wolverine_pass_access.h"
        (sdk/"include/rex/graphics/wolverine_pass_access.h").write_bytes(h.read_bytes())
    print("Wolverine upload batching: pinned SDK anchors and idempotence verified")

if __name__=="__main__":
    main()
