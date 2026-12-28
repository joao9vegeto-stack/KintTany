#ifndef SSSS_BOOT_H
#define SSSS_BOOT_H
#include <stdint.h>
#include <stddef.h>
typedef struct {uint32_t rva, raw, raw_size, virtual_size, characteristics;} SsssSection;
typedef struct {uint32_t iat, trampoline; const char *dll,*name;} SsssImport;
typedef struct {
    uint32_t image_base,image_size,header_size,entry;
    const SsssSection *sections; size_t nsections;
    const SsssImport *imports; size_t nimports;
} SsssImage;
extern const SsssImage ssss_image;
int ssss_map_image(const void *file,size_t length);
int ssss_abi_selftest(void);
size_t ssss_supported_imports(void);
#endif
