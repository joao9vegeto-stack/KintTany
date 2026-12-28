#include "runtime/loader.h"
#include "runtime/memory.h"
#include "runtime/imports.h"
#include "dx/dx.h"
#include <cstdio>
int main(int argc,char**argv){
    setvbuf(stdout,nullptr,_IONBF,0);setvbuf(stderr,nullptr,_IONBF,0);
    if(argc!=2)return 2;
    if(!loader_load(argv[1])){fprintf(stderr,"SMOKE_PE_LOAD_ERROR %s\n",loader_error());return 3;}
    dx_register_shims();loader_init_context(loader_context());
    fprintf(stderr,"SSSS_REAL_STARTUP_BEGIN entry=%08x\n",loader_entry_point());
    run_entry(loader_context());
    fprintf(stderr,"SSSS_REAL_STARTUP_RETURNED_WITHOUT_CRT_MILESTONE\n");
    return 4;
}
