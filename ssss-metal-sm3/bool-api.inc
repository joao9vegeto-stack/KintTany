
// The caller can set all sixteen independent BOOL constants per stage.
// Do not conflate DEFB literals with the mutable register bank.
static void ssss_shader_bool(X86*c,bool pixel,bool write){
    ComObj*dev=this_device9(c);
    uint32_t start=arg(c,1),data=arg(c,2),count=arg(c,3);
    if(!dev||start>16||count>16-start||
       (count&&(data<0x10000u||!gm_valid(data,4u*count)))){
        com_ret(c,D3DERR_INVALIDCALL);return;
    }
    auto& pl=d9_pipeline(dev->id);
    uint32_t*regs=pixel?pl.pbool:pl.vbool;
    for(uint32_t i=0;i<count;++i){
        if(write)regs[start+i]=rd32(data+i*4);
        else wr32(data+i*4,regs[start+i]);
    }
    com_ret(c,D3D_OK9);
}
void Dev_SetVertexShaderConstantB(X86*c){ssss_shader_bool(c,false,true);}
void Dev_GetVertexShaderConstantB(X86*c){ssss_shader_bool(c,false,false);}
void Dev_SetPixelShaderConstantB(X86*c){ssss_shader_bool(c,true,true);}
void Dev_GetPixelShaderConstantB(X86*c){ssss_shader_bool(c,true,false);}
