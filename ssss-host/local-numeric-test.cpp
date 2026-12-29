#include "local-numeric.hpp"
#include <iostream>
using ssss::num::integer;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::cerr<<"FAIL "<<__LINE__<<"\n";return 1;}}while(0)
int main(){
    CHECK(integer(0,true,0,0,' ')==u"0");
    CHECK(integer(0x80000000,true,0x200,0,' ')==u"-2147483648");
    CHECK(integer(0xffffffff,false,0x200,0,' ')==u"4294967295");
    CHECK(integer(0xffffffff,true,0x800,0,' ')==u"ffffffff");
    CHECK(integer(42,true,0x220,0,' ')==u"+42");
    CHECK(integer(42,false,0x220,0,' ')==u"42");
    CHECK(integer(42,false,0x80c,0,' ')==u"0X2A");
    CHECK(integer(0,false,0x808,0,' ')==u"0");
    CHECK(integer(8,false,0x408,0,' ')==u"010");
    CHECK(integer(17,true,0x240,5,'_')==u"17___");
    CHECK(integer(17,true,0x280,5,'_')==u"___17");
    CHECK(integer(0xffffffff,true,0x300,5,'_')==u"-___1");
    CHECK(integer(42,false,0x908,7,0x00b7)==u"0x\u00b7\u00b7\u00b72a");
    CHECK(integer(5,true,0x200,1,' ')==u"5");
    bool rejected=false;try{integer(1,true,0,65537,' ');}catch(const std::length_error&){rejected=true;}
    CHECK(rejected);
    std::cout<<"{\"checks\":"<<checks<<",\"failures\":0,\"classic_numeric_only\":true}\n";
}
