    {
        // Use original, mapped metadata from the exact PE (not a live
        // Crypto++ instance). Synthetic object and locator only.
        const uint32_t h=0x01a85074u;
        CHECK(rd32(h)==0&&rd32(h+4)==1&&rd32(h+8)==12);
        uint32_t a=rd32(h+12),types[12],offsets[12];
        for(unsigned i=0;i<12;++i){
            uint32_t d=rd32(a+4*i);
            types[i]=rd32(d);offsets[i]=rd32(d+8);
            CHECK(rd32(d+12)==UINT32_MAX);
            CHECK(offsets[i]==(i==1?48u:i>=9?4u:0u));
        }
        uint32_t p=heap_alloc(1024,true);CHECK(p);
        if(p){
            uint32_t obj=p,vt0=p+144,vt4=p+160,vt8=p+176,col0=p+192,col4=p+224,col8=p+256;
            for(auto q:{col0,col4,col8}){wr32(q+12,types[0]);wr32(q+16,h);}
            wr32(col4+4,4);wr32(col8+4,8);
            wr32(vt0-4,col0);wr32(vt4-4,col4);wr32(vt8-4,col8);
            wr32(obj,vt0);wr32(obj+4,vt4);wr32(obj+8,vt8);
            auto cast=[&](uint32_t ptr,uint32_t delta,uint32_t from,uint32_t to){
                return invoke(c,"msvcr100.dll","__RTDynamicCast",{ptr,delta,from,to,0},ARGC_CDECL);
            };
            for(unsigned i=0;i<12;++i){
                if(i==1)continue;
                for(unsigned j=0;j<12;++j){
                    CHECK(cast(obj+offsets[i],0,types[i],types[j])==(j==1?0u:obj+offsets[j]));
                }
            }
            CHECK(cast(obj+8,4,types[9],types[0])==obj);
            CHECK(cast(obj,0,types[9],types[0])==0);
            CHECK(cast(0,0,types[0],types[9])==0);
            // Diamond without virtual bases. The two repeated B subobjects
            // have distinct addresses; a down-cast selects the correct branch.
            uint32_t hh=p+288,aa=p+312,dd=p+352;
            uint32_t tt[5]={types[0],types[3],types[8],types[9],types[8]};
            uint32_t off[5]={0,0,0,4,4},children[5]={4,1,0,1,0};
            wr32(hh+4,5);wr32(hh+8,5);wr32(hh+12,aa);
            for(unsigned i=0;i<5;++i){
                uint32_t d=dd+i*28;wr32(aa+i*4,d);wr32(d,tt[i]);
                wr32(d+4,children[i]);wr32(d+8,off[i]);wr32(d+12,UINT32_MAX);
                wr32(d+20,(i==2||i==4)?2u:0u);
            }
            wr32(col0+16,hh);wr32(col4+16,hh);
            CHECK(cast(obj,0,tt[2],tt[1])==obj);
            CHECK(cast(obj+4,0,tt[4],tt[3])==obj+4);
            CHECK(cast(obj,0,tt[0],tt[2])==0);
            CHECK(cast(obj,0,tt[1],tt[3])==obj+4);
            wr32(dd+3*28+20,0xdu);
            CHECK(cast(obj,0,tt[1],tt[3])==0);
            wr32(dd+2*28+20,0xdu);
            CHECK(cast(obj,0,tt[2],tt[1])==0);
            heap_free(p);
            fprintf(stderr,"SSSS_RTTI_MI_ABI_TESTED: mapped 12-node original hierarchy, repeated-base ambiguity, private bases and vf displacement\n");
        }
    }
