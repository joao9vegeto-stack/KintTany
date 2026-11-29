// Genuine Xenos 2D texture fetch descriptors; unsupported encodings reject.
typedef struct { VkImage image; VkDeviceMemory memory; VkImageView view;
                 VkSampler sampler; XDBuffer staging; } XDTexture;
typedef struct {
   VkDescriptorSetLayout layout;
   VkDescriptorPool pool;
   VkDescriptorSet sets[XOWUE_GPU_MAX_DRAWS];
   XDTexture slots[XOWUE_GPU_MAX_DRAWS][32];
} XDTextureState;
static XDTextureState g_xt={0};

static void XDDestroyTextureSlot(KKVulkanState *state, XDTexture *tx) {
   if (tx->sampler) XD(DestroySampler)(state->device,tx->sampler,NULL);
   if (tx->view) XD(DestroyImageView)(state->device,tx->view,NULL);
   if (tx->image) XD(DestroyImage)(state->device,tx->image,NULL);
   if (tx->memory) state->FreeMemory(state->device,tx->memory,NULL);
   XDDestroyBuffer(state,&tx->staging);
   memset(tx,0,sizeof(*tx));
}
static void XDRecycleFrameTextures(KKVulkanState *state) {
   for (uint32_t i=0;i<XOWUE_GPU_MAX_DRAWS;++i) {
      for (uint32_t slot=0;slot<32;++slot) {
         if (g_xt.slots[i][slot].image || g_xt.slots[i][slot].staging.buffer)
            XDDestroyTextureSlot(state,&g_xt.slots[i][slot]);
      }
      g_xt.sets[i]=VK_NULL_HANDLE;
   }
   if (g_xt.pool) XD(ResetDescriptorPool)(state->device,g_xt.pool,0);
}
static void XDDestroyTextureBackend(KKVulkanState *state) {
   XDRecycleFrameTextures(state);
   if (g_xt.pool) XD(DestroyDescriptorPool)(state->device,g_xt.pool,NULL);
   if (g_xt.layout) XD(DestroyDescriptorSetLayout)(state->device,g_xt.layout,NULL);
   memset(&g_xt,0,sizeof(g_xt));
}
static bool XDInitTextureBackend(KKVulkanState *state) {
   if (g_xt.layout) return g_xt.pool != VK_NULL_HANDLE;
   VkDescriptorSetLayoutBinding binds[32]={0};
   for (uint32_t i=0;i<32;++i) {
      binds[i]=(VkDescriptorSetLayoutBinding){.binding=i,
         .descriptorType=VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
         .descriptorCount=1,.stageFlags=VK_SHADER_STAGE_VERTEX_BIT|VK_SHADER_STAGE_FRAGMENT_BIT};
   }
   VkDescriptorSetLayoutCreateInfo layout={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
      .bindingCount=32,.pBindings=binds};
   if (XD(CreateDescriptorSetLayout)(state->device,&layout,NULL,&g_xt.layout)!=VK_SUCCESS) return false;
   VkDescriptorPoolSize size={.type=VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,
      .descriptorCount=32*XOWUE_GPU_MAX_DRAWS};
   VkDescriptorPoolCreateInfo pool={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_POOL_CREATE_INFO,
      .maxSets=XOWUE_GPU_MAX_DRAWS,.poolSizeCount=1,.pPoolSizes=&size};
   if (XD(CreateDescriptorPool)(state->device,&pool,NULL,&g_xt.pool)!=VK_SUCCESS) return false;
   return true;
}
static bool XDCreate2DTexture(KKVulkanState *state, XDTexture *tx,
                               const uint32_t fetch[6], VkCommandBuffer cmd) {
   const uint32_t width=(fetch[2]&0x1FFFu)+1u;
   const uint32_t height=((fetch[2]>>13u)&0x1FFFu)+1u;
   const VkDeviceSize bytes=(VkDeviceSize)width*height*4u;
   const uint32_t format=fetch[1]&0x3Fu;
   const bool supported=(format==2u||format==6u||format==7u||
       format==8u||format==9u||format==10u||format==25u||
       format==32u||format==54u||
       format==18u||format==19u||format==20u||
       format==51u||format==52u||format==53u);
   if (!width || !height || width>2048u || height>2048u ||
       !supported || bytes>16u*1024u*1024u) return false;
   if (!XDCreateBuffer(state,&tx->staging,bytes,VK_BUFFER_USAGE_TRANSFER_SRC_BIT)) return false;
   if (!xowue_xenos_copy_guest_texture2d(fetch,tx->staging.mapped,(size_t)bytes)) return false;
   XDFlush(state,&tx->staging);
   VkImageCreateInfo image={.sType=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO,
      .imageType=VK_IMAGE_TYPE_2D,.format=VK_FORMAT_R8G8B8A8_UNORM,
      .extent={.width=width,.height=height,.depth=1},
      .mipLevels=1,.arrayLayers=1,.samples=VK_SAMPLE_COUNT_1_BIT,
      .tiling=VK_IMAGE_TILING_OPTIMAL,
      .usage=VK_IMAGE_USAGE_SAMPLED_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,
      .sharingMode=VK_SHARING_MODE_EXCLUSIVE,.initialLayout=VK_IMAGE_LAYOUT_UNDEFINED};
   if (XD(CreateImage)(state->device,&image,NULL,&tx->image)!=VK_SUCCESS) return false;
   VkMemoryRequirements requirements={0};
   XD(GetImageMemoryRequirements)(state->device,tx->image,&requirements);
   VkPhysicalDeviceMemoryProperties props={0};
   state->GetPhysicalDeviceMemoryProperties(state->physical_device,&props);
   uint32_t memoryType=UINT32_MAX;
   for (uint32_t i=0;i<props.memoryTypeCount;++i) {
      if (!(requirements.memoryTypeBits&(1u<<i))) continue;
      if (memoryType==UINT32_MAX) memoryType=i;
      if (props.memoryTypes[i].propertyFlags&VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) {
         memoryType=i; break;
      }
   }
   if (memoryType==UINT32_MAX) return false;
   VkMemoryAllocateInfo alloc={.sType=VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
      .allocationSize=requirements.size,.memoryTypeIndex=memoryType};
   if (state->AllocateMemory(state->device,&alloc,NULL,&tx->memory)!=VK_SUCCESS ||
       XD(BindImageMemory)(state->device,tx->image,tx->memory,0)!=VK_SUCCESS) return false;
   VkImageViewCreateInfo view={.sType=VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO,
      .image=tx->image,.viewType=VK_IMAGE_VIEW_TYPE_2D,
      .format=VK_FORMAT_R8G8B8A8_UNORM,
      .subresourceRange={.aspectMask=VK_IMAGE_ASPECT_COLOR_BIT,.levelCount=1,.layerCount=1}};
   if (XD(CreateImageView)(state->device,&view,NULL,&tx->view)!=VK_SUCCESS) return false;
   VkImageMemoryBarrier barrier={.sType=VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,
      .srcAccessMask=0,.dstAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT,
      .oldLayout=VK_IMAGE_LAYOUT_UNDEFINED,
      .newLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,
      .srcQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,
      .dstQueueFamilyIndex=VK_QUEUE_FAMILY_IGNORED,
      .image=tx->image,
      .subresourceRange={.aspectMask=VK_IMAGE_ASPECT_COLOR_BIT,.levelCount=1,.layerCount=1}};
   state->CmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,
       0,0,NULL,0,NULL,1,&barrier);
   VkBufferImageCopy copy={.bufferOffset=0,.imageSubresource={
      .aspectMask=VK_IMAGE_ASPECT_COLOR_BIT,.layerCount=1},
      .imageExtent={width,height,1}};
   state->CmdCopyBufferToImage(cmd,tx->staging.buffer,tx->image,
      VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,1,&copy);
   barrier.srcAccessMask=VK_ACCESS_TRANSFER_WRITE_BIT;
   barrier.dstAccessMask=VK_ACCESS_SHADER_READ_BIT;
   barrier.oldLayout=VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
   barrier.newLayout=VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL;
   state->CmdPipelineBarrier(cmd,VK_PIPELINE_STAGE_TRANSFER_BIT,
      VK_PIPELINE_STAGE_VERTEX_SHADER_BIT|VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,
      0,0,NULL,0,NULL,1,&barrier);
   return true;
}
static VkFilter XDTranslateFetchFilter(uint32_t filter) {
   return filter==0u ? VK_FILTER_NEAREST : VK_FILTER_LINEAR;
}
static VkSamplerAddressMode XDTranslateFetchClamp(uint32_t clamp) {
   switch (clamp) {
      case 0u: return VK_SAMPLER_ADDRESS_MODE_REPEAT;
      case 1u: return VK_SAMPLER_ADDRESS_MODE_MIRRORED_REPEAT;
      case 6u: case 7u: return VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_BORDER;
      // Xenos mirror-clamp and halfway modes have no exact Vulkan equivalent.
      case 2u: case 3u: case 4u: case 5u:
      default: return VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;
   }
}
static bool XDCreateFetchSampler(KKVulkanState *state, XDTexture *texture,
                                 const uint32_t fetch[6]) {
   const uint32_t mag=(fetch[3]>>19u)&3u;
   const uint32_t min=(fetch[3]>>21u)&3u;
   const uint32_t mip=(fetch[3]>>23u)&3u;
   const uint32_t clampU=(fetch[0]>>10u)&7u;
   const uint32_t clampV=(fetch[0]>>13u)&7u;
   const uint32_t clampW=(fetch[0]>>16u)&7u;
   const VkBorderColor border=(fetch[5]&3u)==1u
      ? VK_BORDER_COLOR_FLOAT_OPAQUE_WHITE
      : VK_BORDER_COLOR_FLOAT_OPAQUE_BLACK;
   VkSamplerCreateInfo sampler={.sType=VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO,
      .magFilter=XDTranslateFetchFilter(mag),.minFilter=XDTranslateFetchFilter(min),
      .mipmapMode=mip==1u ? VK_SAMPLER_MIPMAP_MODE_LINEAR
                          : VK_SAMPLER_MIPMAP_MODE_NEAREST,
      .addressModeU=XDTranslateFetchClamp(clampU),
      .addressModeV=XDTranslateFetchClamp(clampV),
      .addressModeW=XDTranslateFetchClamp(clampW),
      .mipLodBias=0.0f,.anisotropyEnable=VK_FALSE,.maxAnisotropy=1.0f,
      .compareEnable=VK_FALSE,.compareOp=VK_COMPARE_OP_ALWAYS,
      // The current XOWUE upload contains only the base level.
      .minLod=0.0f,.maxLod=0.0f,.borderColor=border,
      .unnormalizedCoordinates=VK_FALSE};
   return XD(CreateSampler)(state->device,&sampler,NULL,&texture->sampler)==VK_SUCCESS;
}
static bool XDPrepare2DTextures(KKVulkanState *state, const XOWUEGuestDraw *draw,
                                VkCommandBuffer cmd, uint32_t drawSlot) {
   if (!draw->texture_2d_mask) return true;
   if (!g_xt.pool || drawSlot>=XOWUE_GPU_MAX_DRAWS) return false;
   VkDescriptorSetAllocateInfo allocate={.sType=VK_STRUCTURE_TYPE_DESCRIPTOR_SET_ALLOCATE_INFO,
      .descriptorPool=g_xt.pool,.descriptorSetCount=1,.pSetLayouts=&g_xt.layout};
   if (XD(AllocateDescriptorSets)(state->device,&allocate,&g_xt.sets[drawSlot])!=VK_SUCCESS)
      return false;
   for (uint32_t slot=0;slot<32;++slot) {
      if (!(draw->texture_2d_mask&(1u<<slot))) continue;
      const uint32_t *fetch=draw->constants+2048u+slot*6u;
      XDTexture *texture=&g_xt.slots[drawSlot][slot];
      if (!XDCreate2DTexture(state,texture,fetch,cmd) ||
          !XDCreateFetchSampler(state,texture,fetch)) return false;
      VkDescriptorImageInfo image={.sampler=texture->sampler,.imageView=texture->view,
         .imageLayout=VK_IMAGE_LAYOUT_SHADER_READ_ONLY_OPTIMAL};
      VkWriteDescriptorSet write={.sType=VK_STRUCTURE_TYPE_WRITE_DESCRIPTOR_SET,
         .dstSet=g_xt.sets[drawSlot],.dstBinding=slot,.descriptorCount=1,
         .descriptorType=VK_DESCRIPTOR_TYPE_COMBINED_IMAGE_SAMPLER,.pImageInfo=&image};
      XD(UpdateDescriptorSets)(state->device,1,&write,0,NULL);
   }
   return true;
}
