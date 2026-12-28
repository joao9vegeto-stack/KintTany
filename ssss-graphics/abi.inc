    // Exercise actual D3D9 object creation, mip chain, DDS byte upload and rejection.
    uint32_t dxmem=heap_alloc(512,true);CHECK(dxmem);
    auto* dxdev=com_new(K_D3D9DEVICE);CHECK(dxdev);
    if(dxmem&&dxdev){
        uint32_t dev=com_view(dxdev,IF_D3DDEVICE9),out=dxmem,src=dxmem+32,info=dxmem+256;
        const char* dll="d3dx9_43.dll";
        CHECK(dev);
        CHECK(invoke(c,dll,"D3DXCreateTexture",{dev,8,4,0,0,21,1,out},8)==0);
        auto* tex=com_this(rd32(out));CHECK(tex&&tex->width==8&&tex->height==4&&tex->surfaces.size()==4);
        if(tex)com_release(tex);
        CHECK(invoke(c,dll,"D3DXCreateCubeTexture",{dev,8,0,0,21,1,out},7)==0);
        tex=com_this(rd32(out));CHECK(tex&&tex->caps&&tex->width==8&&tex->pal_flags==4);
        if(tex)com_release(tex);
        CHECK(invoke(c,dll,"D3DXCreateTexture",{dev,9000,4,1,0,21,1,out},8)!=0&&rd32(out)==0);
        // 4x4 legacy DXT1 DDS, one 8-byte block.
        wr32(src,0x20534444);wr32(src+4,124);wr32(src+8,0x81007);
        wr32(src+12,4);wr32(src+16,4);wr32(src+20,8);wr32(src+76,32);
        wr32(src+80,4);wr32(src+84,0x31545844);wr32(src+108,0x1000);
        for(unsigned i=0;i<8;++i)wr8(src+128+i,0xa0+i);
        CHECK(invoke(c,dll,"D3DXCreateTextureFromFileInMemoryEx",{dev,src,136,0xffffffffu,0xffffffffu,0xffffffffu,0,0,1,0xffffffffu,0xffffffffu,0,info,0,out},15)==0);
        tex=com_this(rd32(out));CHECK(tex&&tex->rmask==0x31545844&&tex->surfaces.size()==1);
        if(tex){auto*s=com_get(tex->surfaces[0]);CHECK(s&&s->blob.size()==8&&!memcmp(s->blob.data(),gm_ptr(src+128),8));com_release(tex);}
        CHECK(rd32(info)==4&&rd32(info+4)==4&&rd32(info+12)==1&&rd32(info+24)==4);
        CHECK(invoke(c,dll,"D3DXCreateTextureFromFileInMemoryEx",{dev,src,135,4,4,1,0,0,1,1,1,0,0,0,out},15)!=0&&rd32(out)==0);
        CHECK(invoke(c,dll,"D3DXCreateTextureFromFileInMemoryEx",{dev,src,136,8,8,1,0,0,1,1,1,0,0,0,out},15)!=0&&rd32(out)==0);
        // Six independent DXT1 faces, verify each surface actually owns its bytes.
        wr32(src+112,0xfe00);
        for(unsigned i=0;i<48;++i)wr8(src+128+i,i);
        CHECK(invoke(c,dll,"D3DXCreateCubeTextureFromFileInMemoryEx",{dev,src,176,4,1,0,0,1,1,1,0,info,0,out},14)==0);
        tex=com_this(rd32(out));CHECK(tex&&tex->caps&&tex->surfaces.size()==6);
        if(tex){
            for(unsigned face=0;face<6;++face){auto*s=com_get(tex->surfaces[face]);CHECK(s&&s->blob.size()==8&&!memcmp(s->blob.data(),gm_ptr(src+128+face*8),8));}
            com_release(tex);
        }
        CHECK(rd32(info+20)==5);
        CHECK(invoke(c,"wininet.dll","InternetGetConnectedState",{info,0},2)==0&&rd32(info)==32);
    }
    if(dxdev)com_release(dxdev);
    if(dxmem)heap_free(dxmem);
