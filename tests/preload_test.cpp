#include "wolverine_preload.h"
#include <cassert>
#include <thread>
#include <vector>
int main() {
  logan::Preload p;
  assert(p.Percent(0,0)==0 && p.Percent(936,937)==99);
  p.total=937;
  std::vector<std::thread> workers;
  for(unsigned i=0;i<4;++i) workers.emplace_back([&,i]{
    for(unsigned j=i;j<937;j+=4) p.FinishPipeline(j!=311);
  });
  for(auto& w:workers) w.join();
  assert(p.failed==1 && p.completed==937 && p.Percent(p.completed,p.total)==100);
  p.Begin();
  assert(!p.failed && !p.completed && !p.total && p.phase==p.Reading);
}
