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
  // Duplicate HUD requests must not displace the next guest frame.
  HalfRateClock late;
  late.Sent(1,tick);
  assert(!late.ShouldPaint(1+2*tick,tick,false,1));
  assert(late.ShouldPaint(1+3*tick,tick,true,1));
  late.Sent(1+3*tick,tick);
  assert(late.ShouldPaint(1+4*tick,tick,true,1+3*tick));
  assert(late.ShouldPaint(1+8*tick,tick,false,1+4*tick));
  Watch clock;
  clock.Observe(1,10,493,1000);
  assert(clock.Rebase(72358,0,1012));
  assert(!clock.Rebase(72359,0,1013));
  clock.Observe(1,10,494,1200);
  assert(!clock.Rebase(72359,0,6200));
  assert(!clock.Rebase(72359,67000,6200));
  assert(!clock.Rebase(20,0xfffffff0u,1201));
  ProducerClock producer;
  int64_t wake=1000000000;
  assert(producer.Next(wake,30,1)==wake);
  for (int i=0;i<3000;i++) {
    const auto arrived=wake+(i%2?30000000:18000000);
    auto next=producer.Next(arrived,30,1);
    assert(next-wake==33333333);
    wake=next;
  }
  wake+=300000000;
  assert(producer.Next(wake,30,1)==wake);
  assert(producer.Next(wake+1,60,1)==wake+1);
  assert(producer.Next(wake+2,60,2)==wake+2);
  assert(producer.Next(wake+3,120,2)==wake+3);
  Governor backpressure;
  for (int i=0;i<27;++i)backpressure.Sample(40,30,1,900,12);
  assert(backpressure.percent==90);
  for (int i=0;i<250;++i)backpressure.Sample(33.33,30,1,900);
  assert(backpressure.percent==95);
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
