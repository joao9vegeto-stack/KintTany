#include "register-bank.h"
#include <array>
#include <cassert>
#include <cstdint>
#include <cstdio>
int main(){
    using ssss_register_bank::update;
    std::array<uint32_t,16> bank{},src{};
    assert(!update(bank.data(),src.data(),sizeof bank));
    src[0]=0x80000000u;src[1]=0x7fc00001u;src[2]=0x7f800000u;
    assert(update(bank.data(),src.data(),16));
    assert(!update(bank.data(),src.data(),16));
    assert(bank[0]==0x80000000u&&bank[1]==0x7fc00001u&&bank[2]==0x7f800000u);
    src[1]=0x7fc00002u;assert(update(bank.data(),src.data(),16));
    assert(bank[1]==0x7fc00002u);
    src[4]=0x12345678u;assert(update(bank.data()+4,src.data()+4,16));
    assert(bank[4]==0x12345678u&&bank[1]==0x7fc00002u&&bank[8]==0);
    assert(!update(nullptr,nullptr,0));
    puts("SSSS_REGISTER_BANK_BIT_EXACT_OK");
}
