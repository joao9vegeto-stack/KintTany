#include "wolverine_policy.h"
#include <cassert>
#include "wolverine_fps.h"
int main() {
  using namespace logan;
  static_assert(Interval(30)==2 && Interval(60)==1 && Interval(120)==0);
  static_assert(Rate(30,60)==60 && Rate(60,120)==120 && Rate(24,60)==24);
  static_assert(Rate(0,120)==0 && Rate(60,30)==60);
  static_assert(Scene(-2)==100 && Scene(67)==67 && Scene(0)==0);
  HalfRateClock grid;
  constexpr double tick = 1./60;
  for (int i=0;i<600;++i) {
    double t=1+i*tick;
    assert(grid.Due(t,tick)==(i%2==0));
    if (i%2==0) grid.Sent(t,tick);
  }
  grid.Sent(11+tick,tick);
  assert(grid.Due(11+2*tick,tick));
  grid.Sent(16,tick);
  assert(!grid.Due(16+tick,tick));
  assert(grid.Due(16+2*tick,tick));
  PresentationRate meter;
  assert(meter.Read(0,400)==-1);
  for (int i=1; i<120; ++i) assert(meter.Read(i/120.,400+i/4)==-1);
  assert(meter.Read(1,430)==30);
  assert(meter.Read(2,430)==0);
  assert(meter.Read(3,490)==60);
  assert(meter.Read(6,530)==-1);
  assert(meter.Read(7,650)==120);
  FilterGovernor filter;
  for (int i=0; i<100; ++i) assert(!filter.Sample(50,60,1,0));
  for (int i=0; i<49; ++i) assert(!filter.Sample(40,60,1,200));
  assert(filter.Sample(40,60,1,200));
  for (int i=0; i<360; ++i) assert(filter.Sample(16.7,60,2,200));
  for (int i=0; i<359; ++i) assert(filter.Sample(16.7,60,1,200));
  assert(!filter.Sample(16.7,60,1,200));
  Governor overloaded;
  for (int i=0; i<52; ++i) overloaded.Sample(40,120,0,1100);
  assert(overloaded.percent==95);
  Governor g;
  for (int i=0; i<1000; ++i) g.Sample(33,60,0,4);
  assert(g.percent==100);
  for (int i=0; i<120; ++i) g.Sample(i==5 ? 100 : 16.7,60,0,200);
  assert(g.percent==100);
  for (int i=0; i<120; ++i) g.Sample(24,60,0,200);
  assert(g.percent==95);
  for (int i=0; i<720; ++i) g.Sample(24,60,0,200);
  assert(g.percent==75);
  for (int i=0; i<360; ++i) g.Sample(16.7,60,0,200);
  assert(g.percent==80);
  for (int i=0; i<1000; ++i) g.Sample(33.4,30,2,200);
  assert(g.percent==80);
  for (int i=0; i<1000; ++i) g.Sample(33.4,30,0,200);
  assert(g.percent==100);
  for (int i=0; i<1000; ++i) g.Sample(33.4,30,2,200);
  assert(g.percent==85);
}
