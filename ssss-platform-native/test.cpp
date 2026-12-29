#include "crash.hpp"
#include <array>
#include <cstdio>
#include <cstdlib>
#include <cstring>
using namespace ssss::platform;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::fprintf(stderr,"FAIL %d %s\n",__LINE__,#x);return 1;}}while(0)
int main(){
    constexpr uint32_t base=0x10000u;
    std::array<uint8_t,1024> b{};
    auto valid=[&](uint32_t a,size_t n){return a>=base&&a-base<=b.size()&&n<=b.size()-(a-base);};
    auto r8=[&](uint32_t a){if(!valid(a,1))std::abort();return b[a-base];};
    auto r32=[&](uint32_t a){if(!valid(a,4))std::abort();uint32_t v;std::memcpy(&v,b.data()+(a-base),4);return v;};
    auto w32=[&](uint32_t a,uint32_t v){if(!valid(a,4))std::abort();std::memcpy(b.data()+(a-base),&v,4);};
    CHECK(comment(0,valid,r8).empty());
    CHECK(comment(1,valid,r8)=="[invalid]");
    b[0]='a';b[1]=10;b[2]='b';CHECK(comment(base,valid,r8)=="a?b");
    b.fill('x');CHECK(comment(base,valid,r8).size()==523);
    CHECK(comment(base+1023,valid,r8)=="x[invalid]");
    CHECK(comment(UINT32_MAX,valid,r8)=="[invalid]");
    b.fill(0);
    const uint32_t ptr=base+8,rec=base+32;
    w32(ptr,rec);w32(rec,0xc0000005);w32(rec+4,1);w32(rec+12,0x401000);w32(rec+16,2);
    auto c=parse(0xc0000005,ptr,77,valid,r32);
    CHECK(c.record_valid&&c.code==0xc0000005&&c.build==77);
    CHECK(c.record_code==c.code&&c.address==0x401000&&c.flags==1&&c.parameter_count==2);
    CHECK(!parse(1,0,0,valid,r32).record_valid);
    CHECK(!parse(1,UINT32_MAX-3,0,valid,r32).record_valid);
    w32(rec+16,16);CHECK(!parse(1,ptr,0,valid,r32).record_valid);
    w32(ptr,base+1010);CHECK(!parse(1,ptr,0,valid,r32).record_valid);
    w32(ptr,0);CHECK(!parse(1,ptr,0,valid,r32).record_valid);
    std::printf("SSSS_PLATFORM_CRASH_PARSER_OK %u\n",checks);
}
