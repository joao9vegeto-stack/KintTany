#pragma once
// Bounds-checked D3DX9 CTAB payload parser. Offsets are relative to the
// 28-byte header immediately after the CTAB FourCC, not host pointers.
// Reflection metadata only; no fabricated ID3DXConstantTable or setter.
#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <stdexcept>
#include <set>
#include <utility>
namespace ssss::ctab {
struct Type{
    uint16_t cls=0,kind=0,rows=0,columns=0,elements=0;
    uint32_t logical_bytes=0;
    std::string member_name;
    std::vector<Type> members;
};
struct Constant{
    std::string name;
    uint16_t regset=0,index=0,count=0;
    uint32_t default_offset=0;
    Type type;
};
struct Table{
    std::string creator,target;
    uint32_t version=0,flags=0;
    std::vector<Constant> constants;
};
class Reader{
    const uint8_t* p;size_t n;unsigned nodes=0;
    std::set<uint32_t> stack;
    void require(uint64_t off,uint64_t bytes)const{
        if(off>n||bytes>n-off)throw std::runtime_error("CTAB range");
    }
    uint16_t u16(uint32_t a)const{require(a,2);return uint16_t(p[a])|(uint16_t(p[a+1])<<8);}
    uint32_t u32(uint32_t a)const{require(a,4);return uint32_t(p[a])|(uint32_t(p[a+1])<<8)|(uint32_t(p[a+2])<<16)|(uint32_t(p[a+3])<<24);}
    std::string str(uint32_t a)const{
        require(a,1);std::string s;
        for(size_t i=a;i<n&&s.size()<4096;++i){if(!p[i])return s;s+=char(p[i]);}
        throw std::runtime_error("CTAB unterminated name");
    }
    Type type(uint32_t a,unsigned depth){
        if(depth>24||++nodes>8192||!stack.insert(a).second)throw std::runtime_error("CTAB cyclic or excessive types");
        require(a,16);
        Type t;t.cls=u16(a);t.kind=u16(a+2);t.rows=u16(a+4);t.columns=u16(a+6);t.elements=u16(a+8);
        uint16_t members=u16(a+10);uint32_t list=u32(a+12);
        if(t.cls>5||t.kind>19||!t.elements||members>1024)throw std::runtime_error("CTAB type");
        uint64_t bytes=0;
        if(t.cls==5){
            if(!members)throw std::runtime_error("CTAB empty struct");
            require(list,uint64_t(members)*8);
            for(unsigned i=0;i<members;++i){
                std::string name=str(u32(list+i*8));if(name.empty())throw std::runtime_error("CTAB member name");
                Type child=type(u32(list+i*8+4),depth+1);bytes+=child.logical_bytes;
                child.member_name=std::move(name);t.members.emplace_back(std::move(child));
            }
        }else{
            if(members||!t.rows||!t.columns||t.rows>4||t.columns>4)throw std::runtime_error("CTAB dimensions");
            bytes=uint64_t(t.rows)*t.columns*4;
        }
        bytes*=t.elements;
        if(bytes>64u*1024u*1024u)throw std::runtime_error("CTAB size");
        t.logical_bytes=uint32_t(bytes);stack.erase(a);return t;
    }
public:
    Reader(const uint8_t* data,size_t size):p(data),n(size){
        if(!p||n<28||n>1024u*1024u)throw std::runtime_error("CTAB size");
    }
    Table read(){
        if(u32(0)!=28)throw std::runtime_error("CTAB header");
        Table t;t.creator=str(u32(4));t.version=u32(8);t.flags=u32(20);t.target=str(u32(24));
        if((t.version>>16)!=0xfffe&&(t.version>>16)!=0xffff)throw std::runtime_error("CTAB shader version");
        uint32_t count=u32(12),off=u32(16);
        if(count>4096)throw std::runtime_error("CTAB count");
        require(off,uint64_t(count)*20);
        std::set<std::string> names;
        for(uint32_t i=0;i<count;++i){
            uint32_t a=off+i*20;Constant c;c.name=str(u32(a));c.regset=u16(a+4);c.index=u16(a+6);c.count=u16(a+8);
            c.default_offset=u32(a+16);
            if(c.name.empty()||!names.insert(c.name).second||c.regset>3||uint32_t(c.index)+c.count>65536)
                throw std::runtime_error("CTAB constant");
            c.type=type(u32(a+12),0);
            // Default blocks use register-padded storage: do not infer
            // logical byte count as physical default-value storage.
            if(c.default_offset)require(c.default_offset,4);
            t.constants.push_back(std::move(c));
        }
        return t;
    }
};
}
