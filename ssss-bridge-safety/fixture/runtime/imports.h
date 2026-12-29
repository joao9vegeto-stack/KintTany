#pragma once
#include "guest.h"
constexpr uint8_t ARGC_CDECL=0xff,ARGC_UNKNOWN=0xfe;
bool imports_is_trampoline(uint32_t);
const char*imports_describe(uint32_t);
uint8_t imports_argc(uint32_t);
bool imports_dispatch(X86*,uint32_t);
