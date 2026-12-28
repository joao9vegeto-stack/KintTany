    // Exact VC10 layout and EDX:EAX 64-bit streamsize, using synthetic
    // in-memory derived stream buffers; no virtual callback required.
    uint32_t sb=heap_alloc(256,true);CHECK(sb!=0);
    if(sb){
        uint32_t storage=sb+64,source=sb+128,dest=sb+192;
        for(unsigned j=0;j<2;++j){
            const bool wide=j!=0;uint32_t unit=wide?2:1;
            const std::string t=wide?"_W":"D",ptr=wide?"PA_W":"PAD",cptr=wide?"PB_W":"PBD",
                 cls="?$basic_streambuf@"+t+"U?$char_traits@"+t+"@std@@@std@@";
            auto call=[&](const char*n,const std::string&sig,std::initializer_list<uint32_t>args,uint8_t cleanup){
                std::string name="?"+std::string(n)+"@"+cls+sig;c.r[R_ECX]=sb;
                return invoke(c,"msvcp100.dll",name.c_str(),args,cleanup);
            };
            memset(gm_ptr(sb),0,60);
            wr32(sb+16,sb+8);wr32(sb+20,sb+12);wr32(sb+32,sb+24);wr32(sb+36,sb+28);wr32(sb+48,sb+40);wr32(sb+52,sb+44);
            for(unsigned i=0;i<4;++i){if(wide)wr16(source+i*2,'a'+i);else wr8(source+i,'a'+i);}
            call("setp","IAEX"+ptr+"0@Z",{storage,storage+8*unit},2);
            CHECK(call("pbase","IBE"+ptr+"XZ",{},0)==storage);
            CHECK(call("pptr","IBE"+ptr+"XZ",{},0)==storage);
            CHECK(call("epptr","IBE"+ptr+"XZ",{},0)==storage+8*unit);
            CHECK(call("xsputn","MAE_J"+cptr+"_J@Z",{source,4,0},3)==4&&c.r[R_EDX]==0);
            CHECK(!memcmp(gm_ptr(storage),gm_ptr(source),4*unit));
            CHECK(call("pptr","IBE"+ptr+"XZ",{},0)==storage+4*unit);
            call("pbump","IAEXH@Z",{uint32_t(-1)},1);
            CHECK(call("_Pninc","IAE"+ptr+"XZ",{},0)==storage+3*unit);
            call("setg","IAEX"+ptr+"00@Z",{storage,storage,storage+4*unit},3);
            CHECK(call("eback","IBE"+ptr+"XZ",{},0)==storage);
            CHECK(call("xsgetn","MAE_J"+ptr+"_J@Z",{dest,4,0},3)==4&&c.r[R_EDX]==0);
            CHECK(!memcmp(gm_ptr(dest),gm_ptr(source),4*unit));
            CHECK(call("gptr","IBE"+ptr+"XZ",{},0)==storage+4*unit);
            call("gbump","IAEXH@Z",{uint32_t(-1)},1);
            CHECK(call("uflow",wide?"MAEGXZ":"MAEHXZ",{},0)=='d');
        }
        memset(gm_ptr(sb),0,56);wr32(sb+12,2);wr32(sb+20,0x200);wr64(sb+32,0x100000002ull);
        c.r[R_ECX]=sb;CHECK(invoke(c,"msvcp100.dll","?rdstate@ios_base@std@@QBEHXZ",{},0)==2);
        c.r[R_ECX]=sb;CHECK(!invoke(c,"msvcp100.dll","?good@ios_base@std@@QBE_NXZ",{},0));
        c.r[R_ECX]=sb;CHECK(invoke(c,"msvcp100.dll","?setf@ios_base@std@@QAEHH@Z",{8},1)==0x200&&rd32(sb+20)==0x208);
        c.r[R_ECX]=sb;CHECK(invoke(c,"msvcp100.dll","?width@ios_base@std@@QAE_J_J@Z",{10,0},2)==2&&c.r[R_EDX]==1&&rd64(sb+32)==10);
        heap_free(sb);
    }
