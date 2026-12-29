
static void ssss_bool_test(){
    const uint32_t dev=device(),other=device(),data=sc(0x500),out=sc(0x540);
    for(const auto pair: {std::array<uint32_t,2>{98,99},{113,114}}){
        CHECK(call_method(dev,pair[1],{0,out,16})==0);
        for(unsigned i=0;i<16;++i)CHECK(rd32(out+4*i)==0);
        wr32(data,0xffffffffu);wr32(data+4,0);wr32(data+8,2);
        CHECK(call_method(dev,pair[0],{2,data,3})==0);
        CHECK(call_method(dev,pair[1],{2,out,3})==0);
        CHECK(rd32(out)==0xffffffffu&&rd32(out+4)==0&&rd32(out+8)==2);
        CHECK(call_method(other,pair[1],{2,out,3})==0);
        CHECK(rd32(out)==0&&rd32(out+4)==0&&rd32(out+8)==0);
        CHECK(call_method(dev,pair[0],{15,data,2})!=0);
        CHECK(call_method(dev,pair[1],{0,GUEST_SIZE-2,1})!=0);
        CHECK(call_method(dev,pair[0],{0xffffffffu,data,1})!=0);
        CHECK(call_method(dev,pair[0],{0,0,1})!=0);
        CHECK(call_method(dev,pair[1],{2,out,3})==0&&rd32(out)==0xffffffffu);
    }
    wr32(data,1);
    CHECK(call_method(dev,113,{3,data,1})==0);
    CHECK(call_method(dev,99,{3,out,1})==0&&rd32(out)==0);
    CHECK(call_method(dev,114,{3,out,1})==0&&rd32(out)==1);
    CHECK(call_method(dev,89,{0x44})==0);
    const float quad[3][5]={{0,0,0.5f,1,0},{8,0,0.5f,1,0},{0,8,0.5f,1,0}};
    std::memcpy(gm_ptr(sc(0x600)),quad,sizeof quad);
    const uint32_t before=gpu_draws;
    gpu_capture=true;
    CHECK(call_method(dev,83,{4,1,sc(0x600),20})==0);
    gpu_capture=false;
    CHECK(gpu_draws==before+1);
    CHECK(captured.vbool[2]==0xffffffffu&&captured.vbool[3]==0);
    CHECK(captured.pbool[2]==0xffffffffu&&captured.pbool[3]==1);
    wr32(data,0);CHECK(call_method(dev,113,{3,data,1})==0);
    CHECK(captured.pbool[3]==1); // snapshot owns values, no mutable pointers.
    call_method(dev,2);call_method(other,2);
}
