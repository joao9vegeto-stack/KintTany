#pragma once
#include <cstdint>
#include <cstdlib>
// Compact text-column counts measured from the user's private 640x360
// real GPU readbacks. No game artwork stored in the repository.
// 0 unknown, 1 story, 2 local Battle, 3 online Battle.
namespace ssss_menu {
inline constexpr unsigned story[22]={44,55,69,49,29,54,59,38,45,49,54,39,44,66,49,45,47,33,46,64,57,20};
inline constexpr unsigned local[22]={37,47,54,30,63,48,46,54,37,42,50,47,56,61,53,44,52,40,43,50,62,15};
inline constexpr unsigned online[22]={0,0,9,52,60,35,49,39,53,46,51,39,61,45,36,44,46,61,50,0,0,0};
inline unsigned classify_counts(const unsigned* v){
    const unsigned*refs[]={story,local,online};
    double best=2,second=2;unsigned choice=0;
    for(unsigned j=0;j<3;++j){
        unsigned delta=0,total=0;
        for(unsigned i=0;i<22;++i){delta+=unsigned(std::abs(int(v[i])-int(refs[j][i])));total+=v[i]+refs[j][i];}
        double error=total?double(delta)/total:2;
        if(error<best){second=best;best=error;choice=j+1;}
        else if(error<second)second=error;
    }
    return best<0.16&&second-best>0.04?choice:0;
}
inline unsigned classify_rgb(const uint8_t*rgb,uint32_t w,uint32_t h){
    if(!rgb||w<640||h<360||uint64_t(w)*9!=uint64_t(h)*16)return 0;
    unsigned counts[22]={};
    for(unsigned y=296;y<313;++y)for(unsigned x=100;x<540;++x){
        const auto*p=rgb+(uint64_t(y)*h/360*w+uint64_t(x)*w/640)*3;
        unsigned a=p[0],b=p[1],c=p[2],lo=a<b?a:b,hi=a>b?a:b;
        if(c<lo)lo=c;if(c>hi)hi=c;
        if(lo>155&&hi-lo<55)++counts[(x-100)/20];
    }
    return classify_counts(counts);
}
}
