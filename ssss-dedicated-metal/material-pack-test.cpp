#include "material-pack.h"
#include <cassert>
#include <cstdio>
int main(){
    using ssss_material::pack;
    std::vector<uint32_t> values(32*4),out;
    for(unsigned i=0;i<values.size();++i)values[i]=i+1;
    assert(pack(1,1,4,32,2,values,out)&&out.size()==8&&out[0]==1&&out[7]==8);
    values.resize(4);assert(pack(1,1,4,32,2,values,out)&&out.size()==4&&out[3]==4);
    values.resize(16);for(unsigned i=0;i<16;++i)values[i]=i+1;
    assert(pack(2,4,4,8,3,values,out)&&out.size()==12&&out[11]==12);
    assert(pack(3,4,4,8,3,values,out)&&out.size()==12&&out[0]==1&&out[1]==5&&out[2]==9&&out[3]==13&&out[11]==15);
    assert(pack(3,4,4,1,0,values,out)&&out.empty());
    assert(!pack(3,4,4,1,5,values,out));
    assert(!pack(3,4,4,1,4,{1,2,3},out));
    unsigned cases=0;
    for(unsigned cls:{1u,2u,3u})for(unsigned rows=1;rows<=4;++rows)for(unsigned cols=1;cols<=4;++cols){
        if(cls==1&&rows!=1)continue;
        unsigned stride=cls==2?rows:cls==3?cols:1;
        for(unsigned n:{1u,2u,16u,32u})for(unsigned active=0;active<=n*stride;++active)for(unsigned supplied:{0u,1u,2u,16u,32u}){
            std::vector<uint32_t> v(supplied*rows*cols,123);
            assert(pack(cls,rows,cols,n,active,v,out));
            assert(out.size()==std::min(active,stride*std::min(n,supplied))*4);
            ++cases;
        }
    }
    printf("SSSS_MATERIAL_PACK_OK %u cases\n",cases);
}
