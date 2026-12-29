
    // Shell DROPFILES: actual UTF-16/UTF-8 conversion, file count, coordinates,
    // length-only queries, truncation, ownership and malformed data.
    uint32_t dmem=heap_alloc(256,true),dout=heap_alloc(256,true);CHECK(dmem&&dout);
    if(dmem&&dout){
        const char*sh="shell32.dll";
        wr32(dmem,20);wr32(dmem+4,uint32_t(-23));wr32(dmem+8,41);wr32(dmem+16,1);
        const uint16_t names[]={'a','.','t','x','t',0,0x00e7,'.','b','i','n',0,0};
        memcpy(gm_ptr(dmem+20),names,sizeof names);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,UINT32_MAX,0,0},4)==2);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,1,0,0},4)==5);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,1,dout,6},4)==5&&rd16(dout)==0xe7&&rd16(dout+10)==0);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,0,dout,3},4)==2&&rd16(dout)=='a'&&rd16(dout+2)=='.'&&rd16(dout+4)==0);
        CHECK(invoke(c,sh,"DragQueryFileA",{dmem,1,0,0},4)==6);
        CHECK(invoke(c,sh,"DragQueryFileA",{dmem,1,dout,7},4)==6&&rd8(dout)==0xc3&&rd8(dout+1)==0xa7&&rd8(dout+6)==0);
        CHECK(invoke(c,sh,"DragQueryPoint",{dmem,dout},2)==1&&rd32(dout)==uint32_t(-23)&&rd32(dout+4)==41);
        wr32(dmem+12,1);CHECK(invoke(c,sh,"DragQueryPoint",{dmem,dout},2)==0&&rd32(dout+4)==41);
        wr32(dmem+16,0);memset(gm_ptr(dmem+20),0,236);
        memcpy(gm_ptr(dmem+20),"\xc3\xa7.txt",7);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,0,0,0},4)==5);
        CHECK(invoke(c,sh,"DragQueryFileW",{dmem,0,dout,6},4)==5&&rd16(dout)==0xe7);
        wr32(dmem,256);CHECK(invoke(c,sh,"DragQueryFileW",{dmem,UINT32_MAX,0,0},4)==0);
        invoke(c,sh,"DragFinish",{dmem},1);CHECK(heap_owns(dmem));
        wr32(dmem,20);invoke(c,sh,"DragFinish",{dmem},1);CHECK(!heap_owns(dmem));
        heap_free(dout);
    }else{if(dmem)heap_free(dmem);if(dout)heap_free(dout);}
    CHECK(invoke(c,"kernel32.dll","SetThreadIdealProcessor",{0xfffffffeu,0},2)==0);
    CHECK(invoke(c,"kernel32.dll","SetThreadIdealProcessor",{0xfffffffeu,32},2)==0);
    CHECK(invoke(c,"kernel32.dll","SetThreadIdealProcessor",{0xfffffffeu,1},2)==UINT32_MAX);
    CHECK(invoke(c,"kernel32.dll","SetThreadIdealProcessor",{0xdeadbeefu,0},2)==UINT32_MAX);
    CHECK(invoke(c,"user32.dll","LoadImageW",{0,1,0,0,0,0},6)==0);
    CHECK(invoke(c,"user32.dll","LoadImageW",{IMAGE_BASE,1,0,8192,1,0},6)==0);
    CHECK(invoke(c,"user32.dll","LoadImageW",{IMAGE_BASE,1,1,0,0,0},6)==0);
    // Exercise a genuine PE bitmap if one is present; otherwise the
    // invalid resource and unsupported format cases above are still tested.
    std::vector<ResourceName> bitmap_names;
    if(resource_names(2,&bitmap_names))for(const auto& n:bitmap_names){
        if(n.is_string)continue;
        uint32_t bytes=0,ptr=resource_data(resource_find(2,n.id),&bytes);GdiImage im;
        if(!ptr||!gdi_decode_image(ptr,bytes,&im)||im.width<=0||im.height<=0||im.width>4096||im.height>4096)continue;
        uint32_t bm=invoke(c,"user32.dll","LoadImageW",{IMAGE_BASE,n.id,0,3,2,0},6);CHECK(bm);
        if(bm){GdiImage scaled;CHECK(gdi_read_bitmap(bm,&scaled)&&scaled.width==3&&scaled.height==2);gdi_delete_bitmap(bm);}
        break;
    }
    uint32_t bc=heap_alloc(128,true);CHECK(bc);
    if(bc){
        uint32_t first=bc,second=bc+16,msg=bc+32;
        memcpy(gm_ptr(msg),"bad cast test",14);
        c.r[R_ECX]=first;CHECK(invoke(c,crt,"??0bad_cast@std@@QAE@PBD@Z",{msg},1)==first);
        uint32_t vt=rd32(first),own=rd32(first+4);CHECK(vt&&own&&own!=msg&&heap_owns(own)&&rd32(first+8)==1);
        if(vt){
            uint32_t col=rd32(vt-4),td=rd32(col+12),hier=rd32(col+16);
            CHECK(gm_str(td+8)==".?AVbad_cast@std@@"&&rd32(hier+8)==2);
            uint32_t base=rd32(rd32(hier+12)+4);CHECK(gm_str(rd32(base)+8)==".?AVexception@std@@");
        }
        c.r[R_ECX]=second;CHECK(invoke(c,crt,"??0bad_cast@std@@QAE@ABV01@@Z",{first},1)==second);
        uint32_t own2=rd32(second+4);CHECK(rd32(second)==vt&&own2&&own2!=own&&gm_str(own2)=="bad cast test");
        c.r[R_ECX]=first;invoke(c,crt,"??1bad_cast@std@@UAE@XZ",{},0);CHECK(!heap_owns(own)&&rd32(first+4)==0);
        c.r[R_ECX]=second;invoke(c,crt,"??1bad_cast@std@@UAE@XZ",{},0);CHECK(!heap_owns(own2)&&rd32(second+4)==0);
        heap_free(bc);
    }
