#include "wolverine_pass_access.h"
#include <cassert>
int main() {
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
