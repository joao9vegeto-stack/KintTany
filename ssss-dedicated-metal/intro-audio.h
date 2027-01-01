#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>

// Short, pitch-preserving overlap-add for the 48 kHz battle intro stream.
// Input advances by the observed simulation cadence. No allocations, locks,
// guest calls or host clock adjustments inside this signal processor.
namespace ssss_intro {
struct Clock {
    uint64_t last=0;
    double period=0;
    unsigned hits=0;
    float rate=1;
    void tick(bool intro,uint64_t now){
        const uint64_t dt=now-last;
        last=now;
        if(!intro||dt<2000000||dt>160000000){period=0;hits=0;rate=1;return;}
        period=hits?period*.8+double(dt)*.2:double(dt);
        ++hits;
        rate=hits>=3&&period>19000000?
            float(std::clamp(1e9/(60.*period),.25,1.)):1.f;
    }
};
struct Stretch {
    static constexpr int hop=480,margin=192,width=hop*2+2*margin;
    float l[width]{},r[width]{},tailL[hop]{},tailR[hop]{},outL[hop]{},outR[hop]{};
    int pos=hop,advance=width;
    double remainder=0;
    bool first=true;
    void reset(){pos=hop;advance=width;remainder=0;first=true;}
    unsigned required(unsigned frames,float tempo) const {
        const unsigned buffered=hop-pos;
        if(frames<=buffered)return 0;
        const unsigned extra=(frames-buffered-1)/hop;
        return advance+unsigned(remainder+double(std::clamp(tempo,.25f,1.f))*hop*extra);
    }
    template<class Pull> unsigned mix(float* left,float* right,unsigned frames,float tempo,Pull pull){
        unsigned supplied=0;
        tempo=std::clamp(tempo,.25f,1.f);
        for(unsigned i=0;i<frames;++i){
            if(pos==hop){
                int keep=width-advance;
                memmove(l,l+advance,keep*sizeof(float));memmove(r,r+advance,keep*sizeof(float));
                std::fill(l+keep,l+width,0.f);std::fill(r+keep,r+width,0.f);
                pull(l+keep,r+keep,advance);supplied+=advance;
                int best=0;
                if(!first){
                    double peak=-1e30;
                    for(int j=0;j<=2*margin;j+=2){
                        double xy=0,yy=1e-12;
                        for(int k=0;k<hop;k+=6){
                            xy+=tailL[k]*l[j+k]+tailR[k]*r[j+k];
                            yy+=l[j+k]*l[j+k]+r[j+k]*r[j+k];
                        }
                        double v=xy/std::sqrt(yy);
                        if(v>peak){best=j;peak=v;}
                    }
                }
                for(int k=0;k<hop;++k){
                    const float w=first?1.f:float(k)/float(hop);
                    outL[k]=tailL[k]*(1-w)+l[best+k]*w;
                    outR[k]=tailR[k]*(1-w)+r[best+k]*w;
                    tailL[k]=l[best+k+hop];tailR[k]=r[best+k+hop];
                }
                first=false;
                remainder+=double(tempo)*hop;
                advance=int(remainder);remainder-=advance;pos=0;
            }
            left[i]+=outL[pos];right[i]+=outR[pos];++pos;
        }
        return supplied;
    }
};
}
