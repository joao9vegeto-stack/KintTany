#include "wolverine_pass_access.h"
#include <cassert>
static void RegressionTests() {
  wolverine::PassAccess t;
  t.BeginDraw(true); t.Read(0x10000,0x4000); t.BeginPass(true);
  assert(!t.CanUpload(0x10000,0x4000)); assert(t.CanUpload(0x20000,0x4000));
  t.EndDraw(); assert(!t.CanUpload(0x20000,0x4000));
  t.BeginDraw(true); assert(t.CanUpload(0x20000,0x4000));
  t.Read(0x20000,0x4000); assert(!t.CanUpload(0x22000,0x1000));
  t.UnknownWrite(); assert(!t.CanUpload(0x30000,0x4000));
  t.EndPass();t.EndDraw();t.BeginDraw(true);t.Read(0x30000,0x4000);t.BeginPass(true);
  assert(t.CanUpload(0x10000,0x4000));assert(!t.CanUpload(0x30000,0x4000));
  assert(!t.CanUpload(0x1ffff000,0x2000));t.BeginPass(false);
  assert(!t.CanUpload(0x10000,0x4000));
  t.EndDraw(); t.BeginDraw(true);for(int i=0;i<513;++i)t.Read(0x40000,0x1000);
  t.BeginPass(true);assert(!t.CanUpload(0x10000,0x4000));
  t.BeginDraw(false);t.BeginPass(true);assert(!t.CanUpload(0x10000,0x4000));
}

#include "wolverine_constant_install.h"
#include "pass_access_reference.h"
#include <random>
#include <vector>
#include <iostream>
int main() {
  RegressionTests();
  wolverine::PassAccess a;
  wolverine::ReferencePassAccess b;
  std::mt19937 r(67);
  for(int i=0;i<200000;++i) {
    uint32_t start=r()%wolverine::PassAccess::kBytes;
    uint32_t length=(i%19==0)?r()%wolverine::PassAccess::kBytes:r()%131072;
    switch(r()%8) {
      case 0: {bool enabled=r()%5!=0;a.BeginDraw(enabled);b.BeginDraw(enabled);break;}
      case 1: {bool ordinary=r()%5!=0;a.BeginPass(ordinary);b.BeginPass(ordinary);break;}
      case 2: a.EndDraw();b.EndDraw();break;
      case 3: a.EndPass();b.EndPass();break;
      case 4: a.UnknownWrite();b.UnknownWrite();break;
      case 5: a.Read(start,length);b.Read(start,length);break;
      default: assert(a.CanUpload(start,length)==b.CanUpload(start,length));break;
    }
  }
  for(int pass=0;pass<100;++pass) {
    a.BeginDraw(true);b.BeginDraw(true);a.BeginPass(true);b.BeginPass(true);
    const uint32_t start=pass%2?63*4096:0, len=pass%2?8192:a.kBytes;
    a.Read(start,len);b.Read(start,len);
    for(uint32_t p=0;p<128;++p)assert(a.CanUpload(p*4096,4096)==b.CanUpload(p*4096,4096));
    a.EndPass();b.EndPass();a.EndDraw();b.EndDraw();
  }
  auto swap=[](uint32_t* d,uint32_t* s,uint32_t n){for(uint32_t i=0;i<n;++i)d[i]=__builtin_bswap32(s[i]);};
  for(uint32_t n:{0u,1u,2u,63u,64u,65u,127u,128u,129u,2048u}) {
    std::vector<uint32_t> src(n+2),dst(n+2,0xdeadbeefu),expected=dst;
    for(auto& v:src)v=r();
    swap(expected.data()+1,src.data()+1,n);
    assert(wolverine::InstallConstantWords(dst.data()+1,src.data()+1,n,swap)==(n!=0));
    assert(dst==expected);
    assert(!wolverine::InstallConstantWords(dst.data()+1,src.data()+1,n,swap));
    if(n) {src[1+n/2]^=0x80000000u;swap(expected.data()+1,src.data()+1,n);
      assert(wolverine::InstallConstantWords(dst.data()+1,src.data()+1,n,swap));assert(dst==expected);}
  }
  std::cout<<"PASS: 200000 operations and exact constant boundaries\n";
}
