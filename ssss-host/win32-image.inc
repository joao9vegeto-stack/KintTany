
// LoadImageW: real image-backed bitmap resources from the loaded executable.
// Resource lookup and decoding are shared with LoadBitmapW; scaling uses
// the decoded BGRA pixels. File loading, stock icons/cursors, shared handles
// and DIB-section requests remain unsupported rather than returning fake IDs.
static void ssss_load_image_w(X86*c){
    uint32_t instance=arg(c,0),name=arg(c,1),kind=arg(c,2),flags=arg(c,5);
    int32_t w=int32_t(arg(c,3)),h=int32_t(arg(c,4));
    if(instance!=IMAGE_BASE||!name||kind!=0||(flags&~0x40u)||w<0||h<0||w>4096||h>4096){
        set_last_error(87);set_eax(c,0);return;
    }
    uint32_t bytes=0,p=resource_data(resource_find(2,name),&bytes);
    GdiImage src;
    if(!p||!gdi_decode_image(p,bytes,&src)||src.width<=0||src.height<=0||
       src.pixels.size()!=uint64_t(src.width)*src.height){
        set_last_error(1814);set_eax(c,0);return;
    }
    if(!w)w=src.width;if(!h)h=src.height;
    if(w>4096||h>4096){set_last_error(8);set_eax(c,0);return;}
    if(w==src.width&&h==src.height){set_eax(c,gdi_image_bitmap(src));return;}
    GdiImage dst;dst.width=w;dst.height=h;dst.pixels.resize(size_t(w)*h);
    for(int32_t y=0;y<h;++y)for(int32_t x=0;x<w;++x)
        dst.pixels[size_t(y)*w+x]=src.pixels[size_t(int64_t(y)*src.height/h)*src.width+size_t(int64_t(x)*src.width/w)];
    set_eax(c,gdi_image_bitmap(dst));
}
