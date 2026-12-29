
static const char* ssss_named_message="VC10 full message longer than fifteen bytes";
static void ssss_named_caught(X86*c){
    ++catches;uint32_t obj=outer_reg+12-64,msg=rd32(obj+4);
    CHECK(msg&&heap_owns(msg)&&!strcmp((const char*)gm_ptr(msg),ssss_named_message)&&rd32(obj+8)==1);
    if(msg&&heap_owns(msg))heap_free(msg);
    wr32(obj+4,0);wr32(obj+8,0);set_eax(c,continuation);
}
static void ssss_named_test(bool length){
    reset();const char*name=length?".?AVlength_error@std@@":".?AVout_of_range@std@@";
    memcpy(gm_ptr(type+8),name,strlen(name)+1);
    uint32_t data=info(type),handler=stub(data),msg=alloc(128);
    memcpy(gm_ptr(msg),ssss_named_message,strlen(ssss_named_message)+1);
    wr32(data+144+12,imports_alloc_trampoline("tests.dll","vc10 named catch",ssss_named_caught,0));
    publish(outer_reg,0xffffffff,handler,0);
    jmp_buf*env=recomp_msvc_frame_enter(&cpu,handler,data);
    if(!setjmp(*env)){
        uint32_t target=imports_resolve("msvcp100.dll",length?"?_Xlength_error@std@@YAXPBD@Z":"?_Xout_of_range@std@@YAXPBD@Z");
        CHECK(target);cpu.r[R_ESP]-=8;wr32(cpu.r[R_ESP],continuation);wr32(cpu.r[R_ESP]+4,msg);
        imports_dispatch(&cpu,target);CHECK(false);
    }
    CHECK(recomp_msvc_frame_land(&cpu)==continuation&&catches==1);
    wr32(cpu.fs_base,0xffffffff);recomp_msvc_frame_leave(&cpu);heap_free(msg);
}
