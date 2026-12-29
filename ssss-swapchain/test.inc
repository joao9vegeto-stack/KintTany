
static void ssss_swap_test(){
    uint32_t dev=device(),out=sc(0x900),p=sc(0x940);
    uint32_t id=com_this(dev)->id;
    CHECK(call_method(dev,14,{0,out})==0);
    uint32_t chain=rd32(out);CHECK(chain!=0);
    if(!chain){call_method(dev,2);return;}
    uint32_t cid=com_this(chain)->id;
    CHECK(call_method(dev,14,{0,out})==0&&rd32(out)==chain);
    CHECK(call_method(chain,2)==1);
    CHECK(call_method(dev,14,{1,out})!=0&&rd32(out)==0);
    CHECK(call_method(dev,14,{0,GUEST_SIZE-2})!=0);
    CHECK(call_method(chain,9,{p})==0&&rd32(p)==8&&rd32(p+4)==8&&rd32(p+8)==21);
    CHECK(call_method(chain,8,{out})==0&&rd32(out)==dev);
    call_method(dev,2);
    CHECK(call_method(chain,5,{0,0,out})==0);
    uint32_t bb=rd32(out);CHECK(bb!=0);
    CHECK(call_method(dev,18,{0,0,0,out})==0&&rd32(out)==bb);
    if(bb){call_method(bb,2);call_method(bb,2);}
    CHECK(call_method(chain,5,{1,0,out})!=0&&rd32(out)==0);
    CHECK(call_method(chain,9,{GUEST_SIZE-4})!=0);
    CHECK(call_method(dev,29,{8,8,75,0,0,0,out,0})==0);
    uint32_t z=rd32(out);CHECK(z!=0);if(z)call_method(z,2);
    CHECK(call_method(dev,29,{8,8,75,0,0,0,GUEST_SIZE-1,0})!=0);
    CHECK(call_method(dev,29,{0,8,75,0,0,0,out,0})!=0&&rd32(out)==0);
    CHECK(call_method(dev,29,{0xffffffffu,8,75,0,0,0,out,0})!=0);
    CHECK(call_method(dev,16,{p})!=0);
    call_method(dev,2);
    CHECK(com_get(id)!=nullptr);
    call_method(chain,2);
    CHECK(com_get(id)==nullptr&&com_get(cid)==nullptr);
}
