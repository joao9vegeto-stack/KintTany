/* Host-only ABI test memory; production iOS link uses the existing archive. */
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <sys/mman.h>
static uint8_t *p;
static size_t cap;
uint32_t g_image_delta;
int ssss_guest_init(size_t size){
    if(p||!size)return -1;
    void*v=mmap(NULL,size,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANON,-1,0);
    if(v==MAP_FAILED)return -1;p=v;cap=size;return 0;
}
void ssss_guest_destroy(void){if(p)munmap(p,cap);p=NULL;cap=0;}
void *ssss_guest_ptr(uint32_t a,size_t n){if(!p||a<4096||a>cap||n>cap-a)abort();return p+a;}
void *ssss_guest_atomic32(uint32_t a){if(a&3)abort();return ssss_guest_ptr(a,4);}
