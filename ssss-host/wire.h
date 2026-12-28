#pragma once
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct {uint32_t r[8],eip,cf,zf,sf,of,pf,af,fs,top,sw;double st[8];uint32_t xmm[8][4];} Wire;
void ssss_host_import(Wire*,uint32_t);
int ssss_host_is_import(uint32_t);
int ssss_aot_has(uint32_t);
void ssss_aot_enter(Wire*,uint32_t);
#ifdef __cplusplus
}
#endif
