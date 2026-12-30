    // Exact Build 18 upload pattern: SYSTEMMEM top mip to MANAGED full chain.
    for(uint32_t fmt:{21u,28u}){
        CHECK(call_method(dev,23,{8,8,1,0,fmt,2,out,0})==0);uint32_t ms=rd32(out);
        CHECK(call_method(dev,23,{8,8,0,0,fmt,1,out,0})==0);uint32_t md=rd32(out);
        auto*a=com_this(ms);auto*b=com_this(md);CHECK(a&&b&&b->surfaces.size()==4);
        if(a&&b&&b->surfaces.size()==4){
            auto*top=com_get(a->surfaces[0]);CHECK(top);
            if(top)std::memset(top->blob.data(),0x79,top->blob.size());
            CHECK(call_method(dev,31,{ms,md})==0);
            for(uint32_t id:b->surfaces){auto*level=com_get(id);CHECK(level&&!level->blob.empty());if(level)for(auto v:level->blob)CHECK(v==0x79);}
            CHECK(call_method(dev,31,{md,ms})!=0);
        }
        if(ms)call_method(ms,2);if(md)call_method(md,2);
    }
    CHECK(call_method(dev,25,{4,2,0,21,2,out,0})==0);uint32_t cube_src=rd32(out);
    CHECK(call_method(dev,25,{4,2,0,21,0,out,0})==0);uint32_t cube_dst=rd32(out);
    if(cube_src&&cube_dst){
        for(unsigned level=0;level<2;++level)for(unsigned face=0;face<6;++face){
            CHECK(call_method(cube_src,18,{face,level,out})==0);
            auto*surface=com_this(rd32(out));CHECK(surface);
            if(surface)std::memset(surface->blob.data(),int(1+face+6*level),surface->blob.size());
            if(rd32(out))call_method(rd32(out),2);
        }
        CHECK(call_method(dev,31,{cube_src,cube_dst})==0);
        for(unsigned level=0;level<2;++level)for(unsigned face=0;face<6;++face){
            CHECK(call_method(cube_dst,18,{face,level,out})==0);
            auto*surface=com_this(rd32(out));CHECK(surface&&!surface->blob.empty());
            if(surface&&!surface->blob.empty())CHECK(surface->blob[0]==1+face+6*level);
            if(rd32(out))call_method(rd32(out),2);
        }
        CHECK(call_method(dev,31,{cube_dst,cube_src})!=0);
        call_method(cube_src,2);call_method(cube_dst,2);
    }
    CHECK(call_method(dev,36,{4,4,21,2,out,0})==0);uint32_t off_src=rd32(out);
    CHECK(call_method(dev,36,{4,4,21,0,out,0})==0);uint32_t off_dst=rd32(out);
    auto*osrc=com_this(off_src);auto*odst=com_this(off_dst);
    if(osrc&&odst){
        std::memset(osrc->blob.data(),0x71,osrc->blob.size());
        CHECK(call_method(dev,30,{off_src,0,off_dst,0})==0);
        CHECK(osrc->blob==odst->blob);
        CHECK(call_method(dev,30,{off_dst,0,off_src,0})!=0);
    }
    if(off_src)call_method(off_src,2);if(off_dst)call_method(off_dst,2);

    // Full and partial ColorFill, followed by a real readback into SYSTEMMEM.
    CHECK(call_method(dev,28,{4,4,21,0,0,1,out,0})==0);uint32_t rt=rd32(out);
    CHECK(call_method(dev,36,{4,4,21,2,out,0})==0);uint32_t rb=rd32(out);
    if(rt&&rb){
        CHECK(call_method(dev,35,{rt,0,0xff123456u})==0);
        CHECK(call_method(dev,32,{rt,rb})==0);
        auto*read=com_this(rb);CHECK(read&&read->blob.size()>=64);
        if(read&&read->blob.size()>=64){
            uint32_t pixel=0;std::memcpy(&pixel,read->blob.data(),4);CHECK(pixel==0xff123456u);
        }
        CHECK(call_method(dev,32,{rb,rt})!=0);
    }
    if(rt)call_method(rt,2);if(rb)call_method(rb,2);
