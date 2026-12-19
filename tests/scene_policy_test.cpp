#include "wolverine_policy.h"
#include <cassert>
int main() {
  using namespace logan;
  static_assert(Interval(30)==2 && Interval(60)==1 && Interval(120)==0);
  static_assert(Rate(30,60)==60 && Rate(60,120)==120 && Rate(24,60)==24);
  static_assert(Rate(0,120)==0 && Rate(60,30)==60);
  static_assert(Scene(-2)==100 && Scene(67)==67 && Scene(0)==0);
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
