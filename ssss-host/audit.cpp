#include "runtime/loader.h"
#include "runtime/imports.h"
#include "dx/dx.h"
#include <cstdio>
#include <cstring>
#include "actual_imports.inc"
extern "C" int ssss_import_class(uint32_t);
int main(int argc,char**argv){
    if(argc!=2)return 2;
    if(!loader_load(argv[1])){fprintf(stderr,"PE_LOAD_ERROR %s\n",loader_error());return 3;}
    dx_register_shims();
    for(const auto&i:actual_imports){
        uint32_t a=rd32(i.iat);const char*s="missing";
        if(!strcmp(i.dll,"steam_api.dll"))s="authentication_required";
        else if(ssss_import_class(a)==1)s="registered";
        else if(ssss_import_class(a)==2)s="fallback_or_unknown_abi";
        else if(a&&imports_data_address(i.dll,i.name)==a)s="data";
        printf("SSSS_SLOT\t%s\t%s\t%s\n",i.dll,i.name,s);
    }
    return 0;
}
