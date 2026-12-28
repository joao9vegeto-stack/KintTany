#include "runtime/loader.h"
#include "runtime/imports.h"
#include "runtime/memory.h"
#include "dx/dx.h"
#include <cstdio>
#include <cstring>
#include <initializer_list>
#include "actual_imports.inc"
extern "C" int ssss_import_class(uint32_t);
static unsigned checks=0,failures=0;
#define CHECK(x) do{++checks;if(!(x)){++failures;fprintf(stderr,"SSSS_ABI_FAIL line %d: %s\n",__LINE__,#x);}}while(0)
static uint32_t invoke(X86&c,const char*dll,const char*name,std::initializer_list<uint32_t> args,uint8_t expected){
    uint32_t t=imports_resolve(dll,name);
    CHECK(t&&ssss_import_class(t)==1&&imports_argc(t)==expected);
    if(!t||ssss_import_class(t)!=1||imports_argc(t)!=expected)return 0;
    uint32_t old=c.r[R_ESP],sp=old-4u*(uint32_t(args.size())+1),ret=IMAGE_BASE+0x1000;
    wr32(sp,ret);unsigned n=0;
    for(auto a:args)wr32(sp+4+4*n++,a);
    c.r[R_ESP]=sp;
    CHECK(imports_dispatch(&c,t));
    CHECK(c.r[R_ESP]==sp+4+(expected==ARGC_CDECL?0:4u*expected)&&c.eip==ret);
    c.r[R_ESP]=old;return c.r[R_EAX];
}
static void abi_tests(){
    X86 c;loader_init_context(&c);
    const char*crt="msvcr100.dll";
    uint32_t p=invoke(c,crt,"malloc",{32},ARGC_CDECL);
    CHECK(p&&heap_owns(p));
    if(p){
        CHECK(invoke(c,crt,"memset",{p,0x61,8},ARGC_CDECL)==p);
        wr8(p+8,0);CHECK(invoke(c,crt,"strlen",{p},ARGC_CDECL)==8);
        uint32_t q=invoke(c,crt,"realloc",{p,64},ARGC_CDECL);
        CHECK(q&&rd8(q)==0x61);
        if(q){invoke(c,crt,"free",{q},ARGC_CDECL);CHECK(!heap_owns(q));}
    }
    CHECK(invoke(c,"xinput1_3.dll","ord2",{4,0},2)==1167);
    CHECK(invoke(c,"xinput1_3.dll","ord3",{4,0},2)==1167);
    CHECK(invoke(c,"xinput1_3.dll","ord4",{4,0,0},3)==1167);
    uint32_t m=heap_alloc(64,true),n=heap_alloc(64,true),o=heap_alloc(64,true);
    CHECK(m&&n&&o);
    if(m&&n&&o){
        for(unsigned i=0;i<4;++i){wr32(m+20*i,0x3f800000);wr32(n+20*i,0x40000000);}
        CHECK(invoke(c,"d3dx9_43.dll","D3DXMatrixMultiply",{o,m,n},3)==o);
        CHECK(!memcmp(gm_ptr(o),gm_ptr(n),64));
        heap_free(m);heap_free(n);heap_free(o);
    }
    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));
    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));
}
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
    abi_tests();
    printf("SSSS_COMPAT_ABI_TESTS %u %u\n",checks,failures);
    return failures?4:0;
}
