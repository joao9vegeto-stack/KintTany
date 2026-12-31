
#include "d3d9_shader.h"
#include "d3d9_msl.h"
#include "d3d9_glsl.h"
#include "d3d9_wgsl.h"
#include <vector>
#include <string>
#include <fstream>
#include <cstdio>
#include <cstring>
#include <cstdlib>
using namespace d9sh;
static int checks=0,failures=0;
#define CHECK(x) do{++checks;if(!(x)){++failures;std::fprintf(stderr,"SM3 line %d: %s\n",__LINE__,#x);}}while(0)
static std::vector<uint8_t> shader(bool pixel,unsigned b,int literal=-1,bool fog=false){
    std::vector<uint32_t>w={pixel?0xffff0300u:0xfffe0300u};
    if(!pixel){w.insert(w.end(),{0x0200001fu,0x80000000u,0xe00f0000u});}
    if(fog){w.insert(w.end(),{0x0200001fu,0x8000000bu,0x900f0000u});}
    if(literal>=0)w.insert(w.end(),{0x0200002fu,0xe00f0800u+b,uint32_t(literal)});
    uint32_t dst=pixel?0x800f0800u:0xe00f0000u;
    w.insert(w.end(),{0x02000001u,dst,0xa0e40000u,
                      0x01000028u,0xe0000800u+b,
                      0x02000001u,dst,fog?0x90e40000u:0xa0e40001u,
                      0x0000002bu,0x0000ffffu});
    std::vector<uint8_t>bytes(w.size()*4);std::memcpy(bytes.data(),w.data(),bytes.size());return bytes;
}
int main(int argc,char**argv){
    if(argc!=2)return 2;
    for(bool pixel:{false,true}){
        for(unsigned b:{0u,1u,2u,3u,8u,11u,15u}){
            auto bytes=shader(pixel,b);const auto&p=program_for(bytes);
            std::string src,why;
            CHECK(p.ok&&p.bdefs.empty());
            bool ok=pixel?d9msl::pixel_source(p,{},&src,&why):d9msl::vertex_source(p,&src,&why);
            CHECK(ok);if(!ok)std::fprintf(stderr,"%s\n",why.c_str());
            CHECK(src.find("b["+std::to_string(b)+"] != 0u")!=std::string::npos);
            CHECK(src.find(pixel?"[[buffer(2)]]":"[[buffer(18)]]")!=std::string::npos);
            if(ok){std::ofstream f(std::string(argv[1])+"/"+(pixel?"ps":"vs")+std::to_string(b)+".metal");f<<src;CHECK(bool(f));}
            for(int literal:{0,1}){
                const auto&q=program_for(shader(pixel,b,literal));
                CHECK(q.ok&&q.bdefs.count(b)==1);
                ok=pixel?d9msl::pixel_source(q,{},&src,&why):d9msl::vertex_source(q,&src,&why);
                CHECK(ok&&src.find("b["+std::to_string(b)+"]")==std::string::npos);
            }
        }
        const auto&bad=program_for(shader(pixel,16));std::string src,why;
        CHECK(!(pixel?d9msl::pixel_source(bad,{},&src,&why):d9msl::vertex_source(bad,&src,&why)));
    }
    for(bool pixel:{false,true}){
        std::vector<uint32_t>w={pixel?0xffff0300u:0xfffe0300u};
        if(!pixel)w.insert(w.end(),{0x0200001fu,0x80000000u,0xe00f0000u});
        uint32_t dst=pixel?0x800f0800u:0xe00f0000u;
        w.insert(w.end(),{0x02000001u,dst,0xa0e40000u,0x01000026u,0xf0e40000u,
                          0x02000001u,dst,0xa0e40001u,0x00000027u,0x0000ffffu});
        std::vector<uint8_t>bytes(w.size()*4);std::memcpy(bytes.data(),w.data(),bytes.size());
        const auto&p=program_for(bytes);std::string src,why;
        CHECK(p.ok&&p.idefs.empty());
        bool ok=pixel?d9msl::pixel_source(p,{},&src,&why):d9msl::vertex_source(p,&src,&why);
        CHECK(ok);if(!ok)std::fprintf(stderr,"%s\n",why.c_str());
        CHECK(src.find("float4(ic[0])")!=std::string::npos);
        CHECK(src.find(pixel?"[[buffer(3)]]":"[[buffer(19)]]")!=std::string::npos);
        CHECK(src.find(pixel?"vin.clip0":"dot(opos,planes[j])")!=std::string::npos);
        if(ok){std::ofstream f(std::string(argv[1])+"/"+(pixel?"psint":"vsint")+".metal");f<<src;CHECK(bool(f));}
    }
    const auto&p=program_for(shader(true,3,-1,true));
    std::string src,why;
    CHECK(p.ok&&p.inputs.size()==1&&p.inputs[0].usage==11);
    CHECK(d9msl::pixel_source(p,{},&src,&why)&&src.find("float4(vin.fog)")!=std::string::npos);
    {std::ofstream f(std::string(argv[1])+"/psfog.metal");f<<src;CHECK(bool(f));}
    // No invented support on the unchanged non-Metal backends.
    CHECK(!d9glsl::pixel_source(p,{},&src,&why));
    CHECK(!d9wgsl::pixel_source(p,{},&src,&why));
    // Real bytecode: two semantics packed into separate components of one SM3 register.
    auto from_words=[](const std::vector<uint32_t>&w){
        std::vector<uint8_t>b(w.size()*4);std::memcpy(b.data(),w.data(),b.size());return b;
    };
    {
        const auto&v=program_for(from_words({0xfffe0300u,
            0x0200001fu,0x80000000u,0xe00f0000u,
            0x0200001fu,0x80000005u,0xe0030001u,
            0x0200001fu,0x80010005u,0xe00c0001u,
            0x02000001u,0xe00f0000u,0xa0e40000u,
            0x02000001u,0xe00f0001u,0xa0e40001u,0x0000ffffu}));
        CHECK(v.ok&&v.outputs.size()==3);
        CHECK(v.outputs.size()==3&&v.outputs[1].mask==3&&v.outputs[2].mask==12);
        bool ok=d9msl::vertex_source(v,&src,&why);
        CHECK(ok);if(!ok)std::fprintf(stderr,"%s\n",why.c_str());
        CHECK(src.find("ot[0].xy = ov[1].xy;")!=std::string::npos);
        CHECK(src.find("ot[1].zw = ov[1].zw;")!=std::string::npos);
        if(ok){std::ofstream f(std::string(argv[1])+"/vspacked.metal");f<<src;CHECK(bool(f));}
    }
    {
        const auto&p=program_for(from_words({0xffff0300u,
            0x0200001fu,0x80000005u,0x90030000u,
            0x0200001fu,0x80010005u,0x900c0000u,
            0x02000001u,0x800f0800u,0x90e40000u,0x0000ffffu}));
        CHECK(p.ok&&p.inputs.size()==2);
        bool ok=d9msl::pixel_source(p,{},&src,&why);
        CHECK(ok);if(!ok)std::fprintf(stderr,"%s\n",why.c_str());
        CHECK(src.find("pv[0].xy = t[0].xy;")!=std::string::npos);
        CHECK(src.find("pv[0].zw = t[1].zw;")!=std::string::npos);
        if(ok){std::ofstream f(std::string(argv[1])+"/pspacked.metal");f<<src;CHECK(bool(f));}
    }
    {
        const auto&p=program_for(from_words({0xffff0300u,
            0x0200001fu,0x80000005u,0x900f0000u,
            0x0200001fu,0x90000000u,0xa00f0800u,
            0x03000042u,0x800f0000u,0x90e40000u,0xa01b0800u,
            0x02000001u,0x800f0800u,0x80e40000u,0x0000ffffu}));
        CHECK(p.ok);
        bool ok=d9msl::pixel_source(p,{},&src,&why);
        CHECK(ok);if(!ok)std::fprintf(stderr,"%s\n",why.c_str());
        auto sample=src.find("tx0.sample");
        CHECK(sample!=std::string::npos&&src.find(".wzyx",sample)!=std::string::npos);
        if(ok){std::ofstream f(std::string(argv[1])+"/psswizzle.metal");f<<src;CHECK(bool(f));}
    }
    std::printf("SSSS_SM3_BYTECODE_TESTS %d %d\n",checks,failures);
    return failures?1:0;
}
