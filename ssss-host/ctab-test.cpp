#include "ctab.hpp"
#include <iostream>
#include <cstring>
using namespace ssss::ctab;
static unsigned checks=0;
#define CHECK(x) do{++checks;if(!(x)){std::cerr<<"FAIL "<<__LINE__<<"\n";return 1;}}while(0)
static void w16(std::vector<uint8_t>&b,unsigned a,unsigned v){b.at(a)=uint8_t(v);b.at(a+1)=uint8_t(v>>8);}
static void w32(std::vector<uint8_t>&b,unsigned a,uint32_t v){w16(b,a,v);w16(b,a+2,v>>16);}
static bool rejects(const std::vector<uint8_t>&b){try{Reader(b.data(),b.size()).read();return false;}catch(const std::runtime_error&){return true;}}
int main(){
    std::vector<uint8_t>b(192);
    w32(b,0,28);w32(b,4,112);w32(b,8,0xfffe0300);w32(b,12,2);w32(b,16,28);w32(b,24,128);
    // Two constants, vector and struct with a scalar array member.
    w32(b,28,144);w16(b,32,2);w16(b,34,3);w16(b,36,1);w32(b,40,68);w32(b,44,176);
    w32(b,48,152);w16(b,52,2);w16(b,54,4);w16(b,56,2);w32(b,60,84);
    w16(b,68,1);w16(b,70,3);w16(b,72,1);w16(b,74,4);w16(b,76,1);
    w16(b,84,5);w16(b,86,0);w16(b,92,1);w16(b,94,1);w32(b,96,100);
    w32(b,100,160);w32(b,104,164);
    w16(b,164,0);w16(b,166,3);w16(b,168,1);w16(b,170,1);w16(b,172,2);
    memcpy(b.data()+112,"compiler",9);memcpy(b.data()+128,"vs_3_0",7);
    memcpy(b.data()+144,"color",6);memcpy(b.data()+152,"light",6);memcpy(b.data()+160,"x",2);
    // Default pointer is relocated to a real non-overlapping 4-byte area.
    w32(b,44,184);
    auto t=Reader(b.data(),b.size()).read();
    CHECK(t.creator=="compiler"&&t.target=="vs_3_0"&&t.constants.size()==2);
    CHECK(t.constants[0].name=="color"&&t.constants[0].index==3&&t.constants[0].type.logical_bytes==16);
    CHECK(t.constants[1].type.members.size()==1&&t.constants[1].type.logical_bytes==8);
    CHECK(t.constants[1].type.members[0].first=="x"&&t.constants[1].type.members[0].second.elements==2);
    auto x=b;w32(x,0,27);CHECK(rejects(x));
    x=b;w32(x,12,0xffffffff);CHECK(rejects(x));
    x=b;w32(x,16,0xfffffff0);CHECK(rejects(x));
    x=b;w32(x,104,84);CHECK(rejects(x));
    x=b;w32(x,40,190);CHECK(rejects(x));
    x=b;w32(x,44,191);CHECK(rejects(x));
    x=b;w32(x,28,191);x[191]=65;CHECK(rejects(x));
    x=b;w32(x,48,144);CHECK(rejects(x));
    x=b;w16(x,76,0);CHECK(rejects(x));
    x=b;w16(x,74,5);CHECK(rejects(x));
    x=b;w32(x,8,0);CHECK(rejects(x));
    x.resize(20);CHECK(rejects(x));
    std::cout<<"{\"checks\":"<<checks<<",\"failures\":0,\"reflection_parser\":true,\"com_adapter\":false}\n";
}
