"""Overlap real PSO misses inside one recorded submission. No placeholder draws."""
from pathlib import Path

def apply(root: Path):
    pc = 'src/graphics/vulkan/pipeline_cache.cpp'
    ph = 'include/rex/graphics/vulkan/pipeline_cache.h'
    cp = 'src/graphics/vulkan/command_processor.cpp'
    dh = 'include/rex/graphics/vulkan/deferred_command_buffer.h'
    dc = 'src/graphics/vulkan/deferred_command_buffer.cpp'

    def edit(path, old, new):
        f = root / path
        s = f.read_text()
        if s.count(new) == 1:
            return
        if s.count(old) != 1:
            raise RuntimeError(f'Unexpected PSO anchor {path} {old[:80]}')
        f.write_text(s.replace(old, new))

    def after(path, anchor, more):
        edit(path, anchor, anchor + more)

    after(ph, '  bool IsCreatingPipelines() const;', '''
  bool LoganFinishPipelines();''')
    after(ph, '  std::unordered_map<PipelineDescription, Pipeline, PipelineDescription::Hasher> pipelines_;', '''
  // GPU thread only. Map entry addresses survive unordered_map rehash.
  std::vector<PipelineCreationArguments> logan_pending_;
  uint64_t logan_learned_ = 0;''')
    after(pc, '#include <rex/platform.h>', '''
#if REX_PLATFORM_IOS
extern "C" bool xowue2ios_parallel_pso();
extern "C" void xowue2ios_pso_count(uint64_t count);
extern "C" const char* xowue2ios_old_shader_path();
#endif''')
    # Non-null layout with a null pipeline denotes a pending real pipeline.
    # The command processor never passes this value to the Vulkan driver.
    edit(pc, '''    if (found_pipeline == VK_NULL_HANDLE) {
      PipelineCreationArguments creation_arguments;''','''    if (found_pipeline == VK_NULL_HANDLE && pipeline_handle_out &&
        it->second.pipeline_layout.load(std::memory_order_acquire) && !logan_pending_.empty()) {
      pipeline_out = VK_NULL_HANDLE;
      pipeline_layout_out = it->second.pipeline_layout.load(std::memory_order_acquire);
      *pipeline_handle_out = &it->second;
      return true;
    }
    if (found_pipeline == VK_NULL_HANDLE) {
      PipelineCreationArguments creation_arguments;''')
    edit(pc, '''  bool queued_async_creation = false;
  if (use_async) {''','''  bool queued_async_creation = false;
#if REX_PLATFORM_IOS
  // This is separate from SDK async_shader_compilation (which substitutes
  // a placeholder and may omit the draw). The real layout is known now.
  if (pipeline_handle_out && !creation_threads_.empty() && creation_arguments_real.pipeline_layout &&
      xowue2ios_parallel_pso()) {
    pipeline.second.pipeline_layout.store(creation_arguments_real.pipeline_layout,
                                           std::memory_order_release);
    logan_pending_.push_back(creation_arguments_real);
    {
      std::lock_guard<std::mutex> lock(creation_request_lock_);
      creation_queue_.push(creation_arguments_real);
    }
    creation_request_cond_.notify_one();
    queued_async_creation = true;
  }
#endif
  if (!queued_async_creation && use_async) {''')
    edit(pc, '''  return pipeline_out != VK_NULL_HANDLE && pipeline_layout_out != nullptr;
}

bool VulkanPipelineCache::IsCreatingPipelines() const {''','''#if REX_PLATFORM_IOS
  xowue2ios_pso_count(++logan_learned_);
#endif
  return (pipeline_out != VK_NULL_HANDLE || queued_async_creation) && pipeline_layout_out != nullptr;
}

bool VulkanPipelineCache::LoganFinishPipelines() {
  // EndSubmission already drained the queue and joined the workers. Retry
  // a failed creation synchronously before resolving any command offsets.
  for (const auto& item : logan_pending_) {
    if (!item.pipeline->second.pipeline.load(std::memory_order_acquire) &&
        !EnsurePipelineCreated(item)) {
      REXGPU_ERROR("Logan PSO retry failed; refusing invalid submission");
      return false;
    }
  }
  logan_pending_.clear();
  return true;
}

bool VulkanPipelineCache::IsCreatingPipelines() const {''')
    # Offsets are in uintmax_t units. A growing stream may relocate.
    after(dh, '  void Execute(VkCommandBuffer command_buffer);', '''
  void LoganBindPending(void* handle) {
    const auto index = command_stream_.size() + kCommandHeaderSizeElements;
    CmdVkBindPipeline(VK_PIPELINE_BIND_POINT_GRAPHICS, VK_NULL_HANDLE);
    logan_binds_.push_back({index, handle});
  }
  template<class Cache> bool LoganResolveBinds(Cache& cache) {
    for (const auto& bind : logan_binds_) {
      auto& args = *reinterpret_cast<ArgsVkBindPipeline*>(command_stream_.data() + bind.index);
      const typename Cache::PipelineLayoutProvider* layout = nullptr;
      cache.GetPipelineAndLayoutByHandle(bind.handle, args.pipeline, layout);
      if (!args.pipeline || !layout) return false;
    }
    logan_binds_.clear();
    return true;
  }''')
    after(dh, '  std::vector<uintmax_t> command_stream_;', '''
  struct LoganBind { size_t index; void* handle; };
  std::vector<LoganBind> logan_binds_;''')
    after(dc, 'void DeferredCommandBuffer::Reset() {', '\n  logan_binds_.clear();')
    edit(cp, '''    if (pipeline == VK_NULL_HANDLE || pipeline_layout_provider == nullptr) {
      return draw_fail("pipeline_lookup");
    }
  }
  if (current_guest_graphics_pipeline_ != pipeline) {''','''    if ((!pipeline && !pipeline_handle) || !pipeline_layout_provider) {
      return draw_fail("pipeline_lookup");
    }
  }
  if (!pipeline) {
    deferred_command_buffer_.LoganBindPending(pipeline_handle);
    current_guest_graphics_pipeline_ = VK_NULL_HANDLE;
    current_external_graphics_pipeline_ = VK_NULL_HANDLE;
  } else if (current_guest_graphics_pipeline_ != pipeline) {''')
    edit(cp, '      pipeline_cache_->EndSubmission();','''      const auto logan_join = std::chrono::steady_clock::now();
      pipeline_cache_->EndSubmission();
      if (!pipeline_cache_->LoganFinishPipelines() ||
          !deferred_command_buffer_.LoganResolveBinds(*pipeline_cache_)) {
        REXGPU_ERROR("Logan unresolved graphics pipeline");
        return false;
      }
      const auto logan_wait = std::chrono::duration_cast<std::chrono::milliseconds>(
          std::chrono::steady_clock::now() - logan_join).count();
      if (logan_wait >= 25) REXGPU_INFO("Logan PSO join: wait_ms={}", logan_wait);''')

    # Use the same pinned structures and checksums as native storage. Replay
    # legacy data read-only, never extending/truncating the primary file with it.
    edit(pc, '  // Report real replay inputs, including cache misses. These are known', '''  const auto logan_primary_size = pipeline_stored_descriptions.size();
#if REX_PLATFORM_IOS
  logan_learned_ = 0;
  xowue2ios_pso_count(0);
  const auto logan_root = std::filesystem::path(xowue2ios_old_shader_path());
  size_t recovered = 0;
  if (!logan_root.empty()) {
    std::ifstream xs(logan_root / shader_storage_file_path.filename(), std::ios::binary);
    decltype(shader_storage_file_header) xh{};
    if (xs.read(reinterpret_cast<char*>(&xh), sizeof xh) &&
        xh.magic == shader_storage_magic &&
        rex::byte_swap(xh.version_swapped) == ShaderStoredHeader::kVersion) {
      ShaderStoredHeader record{};
      std::vector<uint32_t> words;
      size_t remaining = 32u << 20;
      while (xs.read(reinterpret_cast<char*>(&record), sizeof record)) {
        const size_t count = record.ucode_dword_count;
        if (!count || count > 65535 || count * 4 > remaining) break;
        remaining -= count * 4;
        words.resize(count);
        if (!xs.read(reinterpret_cast<char*>(words.data()), count * 4) ||
            XXH3_64bits(words.data(), count * 4) != record.ucode_data_hash) break;
        if (!shaders_.count(record.ucode_data_hash)) {
          LoadShader(record.type, words.data(), uint32_t(count), record.ucode_data_hash);
          ++recovered;
        }
      }
    }
    std::ifstream ps(logan_root / pipeline_storage_file_path.filename(), std::ios::binary);
    decltype(pipeline_storage_file_header) phdr{};
    if (ps.read(reinterpret_cast<char*>(&phdr), sizeof phdr) &&
        phdr.magic == pipeline_storage_magic && phdr.magic_api == pipeline_storage_magic_api &&
        phdr.version_swapped == pipeline_storage_version_swapped) {
      std::set<uint64_t> known;
      for (const auto& entry : pipeline_stored_descriptions) known.insert(entry.description_hash);
      PipelineStoredDescription item{};
      for (size_t i=0; i<65536 && ps.read(reinterpret_cast<char*>(&item),sizeof item); ++i) {
        const auto& desc = item.description;
        if (desc.GetHash() != item.description_hash) break;
        if (!known.insert(item.description_hash).second ||
            !shaders_.count(desc.vertex_shader_hash) ||
            (desc.pixel_shader_hash && !shaders_.count(desc.pixel_shader_hash)) ||
            !ArePipelineRequirementsMet(desc)) continue;
        pipeline_stored_descriptions.push_back(item);
        shader_translations_needed.emplace(uint64_t(desc.vertex_shader_hash),
                                           uint64_t(desc.vertex_shader_modification));
        if (desc.pixel_shader_hash)
          shader_translations_needed.emplace(uint64_t(desc.pixel_shader_hash),
                                             uint64_t(desc.pixel_shader_modification));
      }
    }
  }
  for (const auto& entry : shaders_) {
    auto* shader = entry.second;
    if (!shader->is_ucode_analyzed()) shader->AnalyzeUcode(ucode_disasm_buffer_);
  }
  REXGPU_INFO("Logan inventory: analyzed={} legacy_shaders={} extra_pipelines={}",
              shaders_.size(), recovered, pipeline_stored_descriptions.size()-logan_primary_size);
#endif
  // Report real replay inputs, including cache misses. These are known''')
    after(pc, '  // bytes in the end), truncate to the last valid pipeline description.', '''
  pipeline_stored_descriptions.resize(logan_primary_size);''')
