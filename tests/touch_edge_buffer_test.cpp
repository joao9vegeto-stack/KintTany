#include "touch_edge_buffer.h"
#include <cassert>
using wolverine::TouchEdges;
int main() {
  // Entire tap between game polls must not vanish.
  TouchEdges b;
  b.Push(true,1); b.Push(false,8);
  assert(b.Read(34)); assert(b.Read(68)); assert(!b.Read(69));
  // Repeated taps, each must have a distinct release between presses.
  b.Clear(); b.stats={};
  for(uint64_t t=100;t<400;t+=75) { b.Push(true,t); b.Push(false,t+10); }
  for(uint64_t t=100;t<450;t+=5) b.Read(t);
  assert(b.stats.down==4 && b.stats.delivered_down==4 && b.stats.delivered_up==4);
  assert(!b.Read(500));
  // Held button, duplicate physical event, then release.
  b.Clear(); b.stats={}; b.Push(true,500); b.Push(true,501);
  assert(b.Read(500)); assert(b.Read(900)); b.Push(false,901); assert(!b.Read(901));
  assert(b.stats.delivered_down==1);
  // Two simultaneous independent controls and cancellation.
  TouchEdges a; a.Push(true,1000); b.Push(true,1000);
  assert(a.Read(1000)&&b.Read(1000)); b.Clear();
  assert(a.Read(1035)&&!b.Read(1035));
  // Expired backlog cannot replay when resuming after a long interruption.
  a.Clear(); a.Push(true,1100); a.Push(false,1105); assert(!a.Read(1800));
  for(uint64_t t=1900;t<2000;t+=2) { a.Push(true,t); a.Push(false,t+1); }
  assert(a.stats.overflow>0); a.Clear(); assert(!a.Read(2000));
}
