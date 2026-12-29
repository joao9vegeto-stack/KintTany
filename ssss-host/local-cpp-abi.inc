    // Test real imported numeric output into the existing guest streambuf,
    // including virtual base layout, width, sign and Unicode fill.
    uint32_t nm=heap_alloc(512,true);CHECK(nm);
    if(nm){
        uint32_t os=nm,base=nm+32,vb=nm+112,sb=nm+144,buf=nm+256;
        wr32(os,vb);wr32(vb+4,base-os);wr32(base+56,sb);wr16(base+64,0xb7);
        wr32(sb+12,buf);wr32(sb+20,sb+12);wr32(sb+28,buf);wr32(sb+36,sb+28);
        wr32(sb+44,64);wr32(sb+52,sb+44);
        const char*stl="msvcp100.dll";
        const char*signedop="??6?$basic_ostream@_WU?$char_traits@_W@std@@@std@@QAEAAV01@H@Z";
        const char*unsignedop="??6?$basic_ostream@_WU?$char_traits@_W@std@@@std@@QAEAAV01@I@Z";
        wr32(base+20,0x300);wr64(base+32,5);c.r[R_ECX]=os;
        CHECK(invoke(c,stl,signedop,{UINT32_MAX},1)==os);
        CHECK(rd16(buf)=='-'&&rd16(buf+2)==0xb7&&rd16(buf+6)==0xb7&&rd16(buf+8)=='1');
        CHECK(rd32(sb+28)==buf+10&&rd32(sb+44)==59&&rd64(base+32)==0);
        wr32(base+20,0x80c);c.r[R_ECX]=os;
        CHECK(invoke(c,stl,unsignedop,{42},1)==os);
        CHECK(rd16(buf+10)=='0'&&rd16(buf+12)=='X'&&rd16(buf+14)=='2'&&rd16(buf+16)=='A');
        CHECK(rd32(sb+28)==buf+18&&rd32(sb+44)==55);
        wr32(base+12,2);c.r[R_ECX]=os;
        CHECK(invoke(c,stl,signedop,{10},1)==os&&rd32(sb+28)==buf+18);
        wr32(base+12,0);wr32(base+56,0);c.r[R_ECX]=os;
        CHECK(invoke(c,stl,signedop,{10},1)==os&&rd32(base+12)==4);
        const char*nh="?set_new_handler@std@@YAP6AXXZP6AXXZ@Z";
        CHECK(invoke(c,stl,nh,{IMAGE_BASE+0x1000},ARGC_CDECL)==0);
        CHECK(invoke(c,stl,nh,{IMAGE_BASE+0x2000},ARGC_CDECL)==IMAGE_BASE+0x1000);
        CHECK(invoke(c,stl,nh,{0},ARGC_CDECL)==IMAGE_BASE+0x2000);
        uint32_t alloc=invoke(c,crt,"??2@YAPAXI@Z",{32},ARGC_CDECL);CHECK(alloc&&heap_owns(alloc));
        if(alloc){invoke(c,crt,"??3@YAXPAX@Z",{alloc},ARGC_CDECL);CHECK(!heap_owns(alloc));}
        const char*ip="iphlpapi.dll";
        wr32(nm,0);
        CHECK(invoke(c,ip,"GetIpAddrTable",{0,nm,0},3)==122&&rd32(nm)==4);
        wr32(nm+4,0xabcdef01);wr32(nm+8,0x12345678);
        CHECK(invoke(c,ip,"GetIpAddrTable",{nm+4,nm,1},3)==0&&rd32(nm+4)==0&&rd32(nm+8)==0x12345678);
        wr32(nm,1);
        CHECK(invoke(c,ip,"GetIpAddrTable",{nm+4,nm,0},3)==122&&rd32(nm)==4);
        CHECK(invoke(c,ip,"GetIpAddrTable",{nm+4,0,0},3)==87);
        const char*term="?set_terminate@@YAP6AXXZP6AXXZ@Z";
        CHECK(invoke(c,crt,term,{IMAGE_BASE+0x1000},ARGC_CDECL)==0);
        CHECK(invoke(c,crt,term,{0},ARGC_CDECL)==IMAGE_BASE+0x1000);
        CHECK(imports_resolve(crt,"?terminate@@YAXXZ"));
        heap_free(nm);
    }
