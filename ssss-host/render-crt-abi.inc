    // Actual CTAB COM vtable/stack dispatch and scalar/vector reflection.
    uint32_t rm=heap_alloc(1024,true);CHECK(rm);
    if(rm){
        uint32_t src=rm,out=rm+256,desc=rm+272,buf=rm+400,num=rm+500,fmt=rm+512,dest=rm+640;
        // Minimal VS3 shader with a CTAB comment: one float4 register.
        wr32(src,0xfffe0300);wr32(src+4,(33u<<16)|0xfffe);wr32(src+8,0x42415443);
        uint32_t ct=src+12;wr32(ct,28);wr32(ct+4,64);wr32(ct+8,0xfffe0300);wr32(ct+12,1);wr32(ct+16,28);wr32(ct+24,80);
        wr32(ct+28,88);wr16(ct+32,2);wr16(ct+34,3);wr16(ct+36,1);wr32(ct+40,48);
        wr16(ct+48,1);wr16(ct+50,3);wr16(ct+52,1);wr16(ct+54,4);wr16(ct+56,1);
        memcpy(gm_ptr(ct+64),"compiler",9);memcpy(gm_ptr(ct+80),"vs_3_0",7);memcpy(gm_ptr(ct+88),"color",6);
        wr32(src+4+34*4,0xffff);
        CHECK(invoke(c,"d3dx9_43.dll","D3DXGetShaderConstantTableEx",{src,0,out},3)==0);
        uint32_t view=rd32(out);CHECK(view&&com_this(view,IF_SSSS_CTAB));
        if(view&&com_this(view,IF_SSSS_CTAB)){
            auto call=[&](unsigned slot,std::initializer_list<uint32_t>args){
                uint32_t target=rd32(rd32(view)+4*slot),old=c.r[R_ESP],sp=old-4*(args.size()+2);
                wr32(sp,IMAGE_BASE+0x1000);wr32(sp+4,view);unsigned i=0;
                for(uint32_t a:args)wr32(sp+8+4*i++,a);
                c.r[R_ESP]=sp;CHECK(imports_dispatch(&c,target));CHECK(c.r[R_ESP]==old);
                c.r[R_ESP]=old;return c.r[R_EAX];
            };
            uint32_t data=call(3,{});CHECK(data&&rd32(data)==28&&call(4,{})==128);
            CHECK(call(5,{desc})==0&&rd32(desc+4)==0xfffe0300&&rd32(desc+8)==1);
            uint32_t h=call(8,{0,0});CHECK(h&&call(9,{0,ct+88})==h);
            CHECK(call(6,{h,desc,0})==0&&rd32(desc+8)==3&&rd32(desc+12)==1&&rd32(desc+40)==16);
            CHECK(call(7,{h})==UINT32_MAX);
            auto*d=com_new(K_D3D9DEVICE);CHECK(d);
            if(d){
                uint32_t dev=com_view(d,IF_D3DDEVICE9);
                for(unsigned i=0;i<4;++i)wr32(buf+4*i,0x3f800000+i);
                CHECK(call(19,{dev,h,buf})==0);
                CHECK(call(18,{dev,h,buf,3})!=0);
                CHECK(call(13,{dev,h,1})!=0);
                com_release(d);
            }
            CHECK(call(1,{})==2&&call(2,{})==1&&call(2,{})==0);
            CHECK(!heap_owns(data));
        }
        memcpy(gm_ptr(buf),"abc 17",7);memcpy(gm_ptr(fmt),"%s %d",6);
        wr32(dest+4,0xdeadbeef);wr32(num,0);
        CHECK(invoke(c,crt,"sscanf_s",{buf,fmt,dest,4,num},ARGC_CDECL)==2);
        CHECK(!strcmp((char*)gm_ptr(dest),"abc")&&rd32(num)==17&&rd32(dest+4)==0xdeadbeef);
        wr32(dest,0xaaaaaaaa);wr32(num,0x11223344);
        CHECK(invoke(c,crt,"sscanf_s",{buf,fmt,dest,2,num},ARGC_CDECL)==0&&rd8(dest)==0&&rd32(dest+4)==0xdeadbeef&&rd32(num)==0x11223344);
        const char*wf="%04d";for(unsigned i=0;i<=strlen(wf);++i)wr16(fmt+2*i,wf[i]);
        CHECK(invoke(c,"user32.dll","wsprintfW",{dest,fmt,17},ARGC_CDECL)==4&&rd16(dest)=='0'&&rd16(dest+4)=='1'&&rd16(dest+6)=='7'&&rd16(dest+8)==0);
        heap_free(rm);
    }
