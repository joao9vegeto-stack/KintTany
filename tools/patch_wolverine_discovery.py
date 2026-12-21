"""Additional iOS replay sources. Keep the pinned SDK cache format unchanged."""
from pathlib import Path
def apply(root):
    path = root / 'src/graphics/vulkan/pipeline_cache.cpp'
    header = Path(__file__).resolve().parents[1]/'src/wolverine_warmup.h'
    dest=path.with_name(header.name)
    if not dest.exists() or dest.read_bytes()!=header.read_bytes():
        dest.write_bytes(header.read_bytes())
    s=path.read_text()
    def insert(anchor,snippet,before=False):
        nonlocal s
        if s.count(snippet)==1: return
        if s.count(anchor)!=1: raise RuntimeError('Unexpected SDK anchor '+anchor)
        s=s.replace(anchor,snippet+anchor if before else anchor+snippet)
    insert('#include <rex/thread.h>', '''
#include "wolverine_warmup.h"
#if REX_PLATFORM_IOS
extern "C" bool xowue2ios_packages(void*, void (*)(void*,bool,const uint32_t*,uint32_t));
#endif
''',True)
    insert('namespace rex::graphics::vulkan {', '''
#if REX_PLATFORM_IOS
extern "C" uint64_t xowue2ios_shader_hash(const void* p,size_t n) {
  return XXH3_64bits(p,n);
}
#endif
''',True)
    # Use a separate anchor: prior patches validate their full multiline inserts.
    insert('  const auto logan_primary_size = pipeline_stored_descriptions.size();', '''
#if REX_PLATFORM_IOS
  const size_t logan_native = shaders_.size();
  const bool logan_predict = xowue2ios_packages(this, [](void* owner, bool vertex,
                                           const uint32_t* words, uint32_t count) {
    auto* cache = static_cast<VulkanPipelineCache*>(owner);
    cache->LoadShader(vertex ? xenos::ShaderType::kVertex : xenos::ShaderType::kPixel,
                      words,count);
  });
  REXGPU_INFO("Logan package import: native={} additional={}",logan_native,shaders_.size()-logan_native);
#endif
''',True)
    insert('  // Create the pipelines.\n  std::vector<PipelineCreationArguments> pipeline_creations;', '''
#if REX_PLATFORM_IOS
  logan_forecast_.clear();
  if(logan_predict) {
    const auto extra=logan::WarmVariants(pipeline_stored_descriptions,
        [&](const PipelineDescription& desc) {
          if(!ArePipelineRequirementsMet(desc)) return false;
          logan_forecast_.push_back(desc.GetHash());
          return true;
        });
    REXGPU_INFO("Logan raster warmup: candidates={}",extra);
  }
#endif
''',True)
    insert('    const PipelineLayoutProvider* found_pipeline_layout =', '''
#if REX_PLATFORM_IOS
    if(!logan_forecast_.empty()) {
      const auto key = description.GetHash();
      auto match=std::find(logan_forecast_.begin(),logan_forecast_.end(),key);
      if(match!=logan_forecast_.end()) {
        logan_forecast_.erase(match);
        REXGPU_INFO("Logan raster hit: hash={:016X} remaining={}", key,logan_forecast_.size());
        // Only persist a forecast once an actual draw requests that exact state.
        if(pipeline_storage_file_) {
          pipeline_storage_file_flush_needed_=true;
          {
            std::lock_guard<std::mutex> lock(storage_write_request_lock_);
            storage_write_pipeline_queue_.emplace_back();
            auto& stored=storage_write_pipeline_queue_.back();
            stored.description_hash=key;
            stored.description=description;
          }
          storage_write_request_cond_.notify_one();
        }
      }
    }
#endif
''',True)
    if path.read_text()!=s: path.write_text(s)
    h=root / 'include/rex/graphics/vulkan/pipeline_cache.h'
    s=h.read_text()
    if 'std::vector<uint64_t> logan_forecast_;' not in s:
        anchor='  std::vector<PipelineCreationArguments> logan_pending_;'
        # Insert outside the parallel patch block.
        alt='  std::unordered_map<PipelineDescription, Pipeline, PipelineDescription::Hasher> pipelines_;'
        assert s.count(anchor)==1 and s.count(alt)==1
        h.write_text(s.replace(alt,'  std::vector<uint64_t> logan_forecast_;\n'+alt))
