#include "wolverine_packages.h"
#include "wolverine_policy.h"
#include "wolverine_warmup.h"
#include <cassert>
#include <chrono>
#include <iostream>
using namespace logan::packages;
static uint64_t HashForTests(const void* data,size_t n) {
  uint64_t h=0;
  auto p=static_cast<const uint8_t*>(data);
  while(n--) h=(h*131)^*p++;
  return h;
}
static void Put(Buffer& b,size_t i,uint32_t v){
  for(int j=3;j>=0;--j) { b[i+j]=uint8_t(v); v>>=8; }
}
static Buffer Code(int stage) {
  Buffer code(84,0);
  Put(code,0,0x102a1100u|stage);Put(code,4,68);Put(code,8,16);
  Put(code,24,36);Put(code,36,4);Put(code,40,12);
  code.back()=uint8_t(7+stage);
  return code;
}
static bool FakeDecode(Bytes in,std::span<uint8_t> out,unsigned bits) {
  if(bits!=18 || in.size()!=out.size()) return false;
  std::copy(in.begin(),in.end(),out.begin());
  return true;
}
struct Desc {
  unsigned pixel_shader_hash;
  bool rasterizer_discard=false,stencil_test_enable=false,cull_front=false,cull_back=true;
  uint64_t GetHash()const { return pixel_shader_hash*4+cull_back*2+cull_front; }
};
struct Item {Desc description;uint64_t description_hash=0;};
int main() {
  auto dir=fs::temp_directory_path()/("logan-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
  fs::create_directories(dir);
  auto ps=Code(0),vs=Code(1);
  auto file=dir/"Test.XxX";
  Buffer data(13+24+5,0);
  Put(data,13,0x9e2a83c1);Put(data,17,kBlock);
  Put(data,21,89);Put(data,25,84);Put(data,29,89);Put(data,33,84);
  data[37]=255;data[39]=84;data[41]=84;
  data.insert(data.end(),vs.begin(),vs.end());
  std::ofstream(file,std::ios::binary).write(reinterpret_cast<char*>(data.data()),data.size());
  Library lib(HashForTests);
  Scanner scan(lib,FakeDecode);
  uint64_t id=0;
  auto files=Discover(dir,HashForTests,id);
  assert(files.size()==1);
  scan.File(file,files[0].length);
  assert(lib.vertex==1 && !lib.bad && lib.streams==1);
  scan.Feed(Bytes(ps).first(61));
  assert(!lib.pixel);
  scan.Feed(Bytes(ps).subspan(61),true);
  scan.Feed(ps,true);scan.Feed(vs,true);
  assert(lib.pixel==1 && lib.vertex==1 && lib.seen.size()==2);
  for(size_t n=0;n<ps.size();n++)scan.Feed(Bytes(ps).first(n),true);
  for(auto p:{0,4,8,24,36,40}) {
    auto bad=ps;Put(bad,p,0xffffffff);bad.back()=99;
    scan.Feed(bad,true);
  }
  assert(lib.seen.size()==2 && !scan.Expand(Bytes(data).subspan(37,11),84));
  auto index=dir/"index";
  assert(lib.Save(index,id));
  Library ok(HashForTests),broken(HashForTests);
  assert(!ok.Restore(index,id+1));
  assert(ok.Restore(index,id) && ok.pixel==1 && ok.vertex==1 && ok.bytes==lib.bytes);
  fs::resize_file(index,50);
  assert(!broken.Restore(index,id) && broken.bytes.empty());
  std::error_code ec;
  fs::last_write_time(file,fs::last_write_time(file)+std::chrono::seconds(2),ec);
  uint64_t modified=0;
  assert(!ec && Discover(dir,HashForTests,modified).size()==1 && modified!=id);
  fs::remove_all(dir);
  std::vector<Item> states;
  for(unsigned i=1;i<=4;i++) {
    states.push_back({Desc{i}});
    if(i!=4)states.push_back({Desc{i,false,false,true,false}});
  }
  auto accept=[](auto&){return true;};
  assert(logan::WarmVariants(states,accept)==1 && states.back().description.cull_front);
  assert(logan::WarmVariants(states,accept)==0);
  logan::Watch watch;
  watch.Observe(1,2,3,100);
  assert(!watch.Rebase(8,0xfffffff0u,110));
  assert(!watch.Rebase(6000,1,111));
  assert(watch.Rebase(0,1000,112) && !watch.Rebase(0,1000,113));
  watch.Observe(1,2,4,120);
  assert(!watch.Rebase(0,1000,5120));
  logan::Governor g;
  for(int i=0;i<600;i++)g.Sample(i%2?50.:1000./60.,30,0,300);
  assert(g.percent==100);
  for(int i=0;i<60;i++)g.Sample(41.,30,0,300);
  assert(g.percent==95);
  std::cout<<"Logan scan, cache, warmup, timer and pacing passed\n";
}
