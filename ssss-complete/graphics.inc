
// D3DX procedural texture evaluation and input declaration reflection.
// Only defined formats are supported; shader model 1 pixel shaders and
// unsupported texture formats return explicit failures.
#include <cmath>
#include "d3d9_shader.h"
static void ssss_f32_write(uint32_t p,float v){uint32_t bits;memcpy(&bits,&v,4);wr32(p,bits);}
static float ssss_f32_read(uint32_t p){uint32_t bits=rd32(p);float v;memcpy(&v,&bits,4);return v;}
static uint32_t ssss_unorm(float v,uint32_t max){
    if(std::isnan(v)||v<=0)return 0;
    if(v>=1)return max;
    return uint32_t(double(v)*max+0.5);
}
static uint16_t ssss_half(float f){
    uint32_t u;memcpy(&u,&f,4);
    uint32_t sign=(u>>16)&0x8000,exp=(u>>23)&255,m=u&0x7fffff;
    if(exp==255)return uint16_t(sign|0x7c00|(m?0x200:0));
    int e=int(exp)-127+15;
    if(e>=31)return uint16_t(sign|0x7c00);
    if(e<=0){
        if(e<-10)return uint16_t(sign);
        m|=0x800000;unsigned shift=unsigned(14-e);
        return uint16_t(sign|((m+((1u<<(shift-1))-1)+((m>>shift)&1))>>shift));
    }
    m+=0xfff+((m>>13)&1);
    if(m&0x800000){m=0;if(++e>=31)return uint16_t(sign|0x7c00);}
    return uint16_t(sign|(uint32_t(e)<<10)|(m>>13));
}
static uint32_t ssss_fill_bpp(uint32_t fmt){
    return fmt==21||fmt==22?4:fmt==36||fmt==113?8:fmt==116?16:0;
}
static void ssss_fill_pixel(uint32_t p,uint32_t fmt,const float v[4]){
    if(fmt==21||fmt==22){
        uint32_t a=fmt==22?255:ssss_unorm(v[3],255);
        wr32(p,(a<<24)|(ssss_unorm(v[0],255)<<16)|(ssss_unorm(v[1],255)<<8)|ssss_unorm(v[2],255));
    }else if(fmt==36){for(unsigned i=0;i<4;++i)wr16(p+2*i,ssss_unorm(v[i],65535));}
    else if(fmt==113){for(unsigned i=0;i<4;++i)wr16(p+2*i,ssss_half(v[i]));}
    else if(fmt==116){for(unsigned i=0;i<4;++i)ssss_f32_write(p+4*i,v[i]);}
}
template<bool Cube> static void ssss_fill_texture(X86*c){
    auto*t=com_this(arg(c,0));uint32_t fn=arg(c,1),data=arg(c,2);
    if(!t||t->kind!=K_D3D9TEXTURE||bool(t->caps)!=Cube||
       fn<0x10000||!gm_valid(fn,1)){set_eax(c,ssss_invalid);return;}
    uint32_t bpp=ssss_fill_bpp(t->rmask);
    if(!bpp){set_eax(c,ssss_unavailable);return;}
    uint32_t levels=Cube?t->pal_flags:uint32_t(t->surfaces.size());
    if(!levels||levels>16){set_eax(c,ssss_invalid);return;}
    std::vector<ComObj*> surfaces;uint64_t total=0;
    for(unsigned f=0;f<(Cube?6u:1u);++f)for(unsigned l=0;l<levels;++l){
        auto*s=Cube?cube_face(t,f,l):texture_level(t,l);
        if(!s||!s->width||!s->height||s->lock_count||s->pitch<uint64_t(s->width)*bpp||
           s->blob.size()<uint64_t(s->pitch)*s->height){set_eax(c,ssss_invalid);return;}
        total+=uint64_t(s->width)*s->height;
        if(total>8u*1024u*1024u){set_eax(c,ssss_unavailable);return;}
        surfaces.push_back(s);
    }
    uint32_t scratch=heap_alloc(48,true);if(!scratch){set_eax(c,0x8007000eu);return;}
    com_addref(t);
    uint32_t hr=0;
    for(unsigned f=0;f<(Cube?6u:1u)&&!hr;++f)for(unsigned l=0;l<levels&&!hr;++l){
        auto*s=surfaces[f*levels+l];uint32_t p=stage_lock(s);
        if(!p){hr=0x8007000eu;break;}
        const float du=1.0f/float(s->width),dv=1.0f/float(s->height);
        for(uint32_t y=0;y<s->height;++y)for(uint32_t x=0;x<s->width;++x){
            float u=(float(x)+0.5f)*du,v=(float(y)+0.5f)*dv;
            float coord[3]={u,v,0},size[3]={du,dv,0};
            if(Cube){
                u=u*2-1;v=v*2-1;
                const float face[6][3]={{1,-v,-u},{-1,-v,u},{u,1,v},{u,-1,-v},{u,-v,1},{-u,-v,-1}};
                memcpy(coord,face[f],sizeof coord);
                for(unsigned j=0;j<3;++j)size[j]=(j==f/2)?0.0f:2*du;
            }
            memset(gm_ptr(scratch),0,16);
            for(unsigned j=0;j<(Cube?3u:2u);++j){
                ssss_f32_write(scratch+16+4*j,coord[j]);ssss_f32_write(scratch+32+4*j,size[j]);
            }
            uint32_t args[]={scratch,scratch+16,scratch+32,data};
            guest_call(c,fn,args,4);
            float rgba[4];for(unsigned j=0;j<4;++j)rgba[j]=ssss_f32_read(scratch+4*j);
            ssss_fill_pixel(p+y*s->pitch+x*bpp,t->rmask,rgba);
        }
        stage_unlock(s);
    }
    heap_free(scratch);com_release(t);set_eax(c,hr);
}
static void ssss_shader_semantics(X86*c){
    uint32_t src=arg(c,0),out=arg(c,1),count=arg(c,2);
    if(!ssss_dx_range(src,8)||(!out&&!count)||(count&&!ssss_dx_range(count,4))){set_eax(c,ssss_invalid);return;}
    size_t extent=0,available=std::min<uint64_t>(uint64_t(GUEST_SIZE)-src,1024u*1024u);
    if(!d9sh::bytecode_extent(gm_ptr(src),available,&extent,nullptr)){set_eax(c,ssss_badimage);return;}
    uint32_t ver=rd32(src),major=(ver>>8)&255;bool pixel=(ver>>16)==0xffff;
    if(pixel&&major<2){set_eax(c,ssss_unavailable);return;}
    std::vector<std::pair<uint32_t,uint32_t>> semantics;
    for(size_t at=1;at<extent/4;){
        uint32_t tok=rd32(src+uint32_t(at*4));size_t n=d9sh::instruction_words(ver,tok);
        if(!n||n>extent/4-at){set_eax(c,ssss_badimage);return;}
        if((tok&0xffff)==d9sh::OP_DCL){
            if(n!=3){set_eax(c,ssss_badimage);return;}
            uint32_t decl=rd32(src+uint32_t((at+1)*4)),reg=rd32(src+uint32_t((at+2)*4));
            uint32_t type=((reg>>28)&7)|((reg&0x1800)>>8),idx=reg&0x7ff;
            if(pixel&&major==2){
                if(type==d9sh::R_INPUT)semantics.emplace_back(10,idx); // COLOR
                else if(type==d9sh::R_ADDR)semantics.emplace_back(5,idx); // TEXCOORD
            }else if(type==d9sh::R_INPUT){
                uint32_t usage=decl&31,usage_index=(decl>>16)&15;
                if(usage>13){set_eax(c,ssss_badimage);return;}
                semantics.emplace_back(usage,usage_index);
            }
        }
        if(semantics.size()>64){set_eax(c,ssss_badimage);return;}
        at+=n;
    }
    if(out&&!ssss_dx_range(out,8ull*semantics.size())){set_eax(c,ssss_invalid);return;}
    if(out)for(unsigned i=0;i<semantics.size();++i){wr32(out+8*i,semantics[i].first);wr32(out+8*i+4,semantics[i].second);}
    if(count)wr32(count,uint32_t(semantics.size()));set_eax(c,0);
}
