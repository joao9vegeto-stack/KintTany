#pragma once
#include <algorithm>
#include <cstdint>
#include <cstddef>
#include <vector>
namespace ssss_material {
inline bool pack(unsigned cls,unsigned rows,unsigned cols,unsigned declared,unsigned active,const std::vector<uint32_t>&values,std::vector<uint32_t>&packed){
    if(cls>3||!rows||rows>4||!cols||cols>4||!declared||declared>4096)return false;
    const unsigned stride=cls==2?rows:cls==3?cols:1;
    if((cls<=1&&rows!=1)||active>stride*declared||values.size()%(rows*cols))return false;
    const unsigned supplied=unsigned(std::min<size_t>(declared,values.size()/(rows*cols)));
    const unsigned registers=std::min(active,stride*supplied);
    packed.assign(size_t(registers)*4,0);
    const unsigned used=std::min(supplied,(registers+stride-1)/stride);
    for(unsigned j=0;j<used;++j)for(unsigned r=0;r<rows;++r)for(unsigned c=0;c<cols;++c){
        const unsigned index=j*stride*4+(cls==2?r*4+c:cls==3?c*4+r:c);
        if(index<packed.size())packed[index]=values[j*rows*cols+r*cols+c];
    }
    return true;
}
}
