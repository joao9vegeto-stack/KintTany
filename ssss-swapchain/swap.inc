
static ComObj *ssss_swap_device(X86*c){
    ComObj *chain=com_this_arg(c);
    if(!chain||chain->kind!=K_D3D9SWAP)return nullptr;
    ComObj*dev=com_get(chain->dev_d3d);
    return dev&&dev->kind==K_D3D9DEVICE?dev:nullptr;
}
static bool ssss_out(uint32_t p,uint32_t n){return p>=0x10000u&&gm_valid(p,n);}
static void ssss_swap_destroy(ComObj*s){
    if(ComObj*dev=com_get(s->dev_d3d)){
        if(dev->d9_swap_id==s->id)dev->d9_swap_id=0;
        com_release(dev);
    }
}
void Dev_GetSwapChain(X86*c){
    ComObj*dev=this_device9(c);uint32_t out=arg(c,2);
    if(!ssss_out(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);
    if(!dev||dev->d3d_version!=9||arg(c,1)!=0){com_ret(c,D3DERR_INVALIDCALL);return;}
    ComObj*s=com_get(dev->d9_swap_id);
    if(s){com_addref(s);}
    else{
        s=com_new(K_D3D9SWAP);
        if(!s){com_ret(c,E_OUTOFMEMORY);return;}
        s->dev_d3d=dev->id;com_addref(dev);dev->d9_swap_id=s->id;
    }
    uint32_t view=com_view(s,IF_D3DSWAPCHAIN9);
    if(!view){com_release(s);com_ret(c,E_OUTOFMEMORY);return;}
    wr32(out,view);com_ret(c,D3D_OK9);
}
static void SsssSwap_GetDevice(X86*c){
    ComObj*dev=ssss_swap_device(c);uint32_t out=arg(c,1);
    if(!ssss_out(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);
    if(!dev){com_ret(c,D3DERR_INVALIDCALL);return;}
    uint32_t view=d9_api_view(dev,IF_D3DDEVICE9);
    if(!view){com_ret(c,E_OUTOFMEMORY);return;}
    com_addref(dev);wr32(out,view);com_ret(c,D3D_OK9);
}
static void SsssSwap_GetBackBuffer(X86*c){
    ComObj*dev=ssss_swap_device(c);uint32_t out=arg(c,3);
    if(!ssss_out(out,4)){com_ret(c,D3DERR_INVALIDCALL);return;}
    wr32(out,0);
    if(!dev||arg(c,1)||arg(c,2)){com_ret(c,D3DERR_INVALIDCALL);return;}
    ComObj*s=device_backbuffer(dev);
    if(!s){com_ret(c,E_OUTOFMEMORY);return;}
    uint32_t view=d9_api_view(s,IF_D3DSURFACE9);
    if(!view){com_ret(c,E_OUTOFMEMORY);return;}
    com_addref(s);wr32(out,view);com_ret(c,D3D_OK9);
}
static void SsssSwap_GetPresentParameters(X86*c){
    ComObj*dev=ssss_swap_device(c);uint32_t out=arg(c,1);
    if(!dev||!ssss_out(out,56)){com_ret(c,D3DERR_INVALIDCALL);return;}
    memcpy(gm_ptr(out),dev->d9_present,56);com_ret(c,D3D_OK9);
}
static void SsssSwap_GetDisplayMode(X86*c){
    ComObj*dev=ssss_swap_device(c);uint32_t out=arg(c,1);
    if(!dev||!ssss_out(out,16)){com_ret(c,D3DERR_INVALIDCALL);return;}
    put_display_mode(out,dev->width,dev->height);
    wr32(out+12,dev->d3d_format);com_ret(c,D3D_OK9);
}
static void SsssSwap_NotAvailable(X86*c){com_ret(c,D3DERR_NOTAVAILABLE);}
static void ssss_present_device(X86*,ComObj*);
static void SsssSwap_Present(X86*c){
    ComObj*dev=ssss_swap_device(c);
    if(!dev||arg(c,5)||arg(c,1)||arg(c,2)||arg(c,3)||arg(c,4)){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    ssss_present_device(c,dev);
}
static const ComMethod ssss_swap_methods[]={
    {"QueryInterface",3,com_QueryInterface},{"AddRef",1,com_AddRef},{"Release",1,com_Release},
    {"Present",6,SsssSwap_Present},{"GetFrontBufferData",2,SsssSwap_NotAvailable},
    {"GetBackBuffer",4,SsssSwap_GetBackBuffer},{"GetRasterStatus",2,SsssSwap_NotAvailable},
    {"GetDisplayMode",2,SsssSwap_GetDisplayMode},{"GetDevice",2,SsssSwap_GetDevice},
    {"GetPresentParameters",2,SsssSwap_GetPresentParameters}
};
