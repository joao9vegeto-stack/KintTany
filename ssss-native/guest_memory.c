/* Bounded guest memory adapter for the AOT CPU model. No executable mappings. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <sys/mman.h>
#include <unistd.h>
static unsigned char *guest;
static size_t guest_size;
uint32_t g_image_delta;
int ssss_guest_init(size_t size) {
    if (guest || !size || size>0x100000000ull) return -1;
    void *p=mmap(NULL,size,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANON,-1,0);
    if (p==MAP_FAILED) return -1;
    guest=p; guest_size=size; return 0;
}
void ssss_guest_destroy(void) {
    if(guest) munmap(guest,guest_size);
    guest=NULL; guest_size=0;
}
void *ssss_guest_ptr(uint32_t addr,size_t n) {
    if(!guest || addr<4096 || (size_t)addr>guest_size || n>guest_size-(size_t)addr) {
        fprintf(stderr,"Guest address fault (0x%08x, %zu)\n",addr,n); abort();
    }
    return guest+addr;
}
void *ssss_guest_atomic32(uint32_t addr) {
    if(addr&3u) { fputs("Unaligned guest atomic\n",stderr); abort(); }
    return ssss_guest_ptr(addr,4);
}
