
static uint32_t ssss_seh_reg,ssss_seh_record,ssss_seh_context,ssss_seh_calls,ssss_seh_filters;
static void ssss_seh_cleanup(X86*c){
    CHECK(c->r[R_EBP]==ssss_seh_reg+16);
    CHECK(rd32(ssss_seh_reg+12)==1 || rd32(ssss_seh_reg+12)==0xffffffffu || rd32(ssss_seh_reg+12)==0xfffffffeu);
    ++ssss_seh_calls;set_eax(c,0);
}
static void ssss_seh_filter(X86*c){
    CHECK(c->r[R_EBP]==ssss_seh_reg+16);
    uint32_t p=arg(c,0);
    CHECK(p==rd32(ssss_seh_reg-4));
    CHECK(rd32(p)==ssss_seh_record&&rd32(p+4)==ssss_seh_context);
    ++ssss_seh_filters;set_eax(c,0);
}
static void ssss_vc10_seh_test(bool eh4){
    reset();ssss_seh_reg=outer_reg;cpu.r[R_ESP]=outer_reg-512;
    ssss_seh_record=alloc(80);ssss_seh_context=alloc(0x2cc);
    uint32_t table=alloc(64),cookieptr=alloc(4),cookie=0xabc01234u;
    uint32_t cleanup=imports_alloc_trampoline("tests.dll","vc10 finally",ssss_seh_cleanup,ARGC_CDECL);
    uint32_t filter=imports_alloc_trampoline("tests.dll","vc10 filter",ssss_seh_filter,ARGC_CDECL);
    uint32_t handler=imports_resolve("msvcr100.dll",eh4?"_except_handler4_common":"_except_handler3");
    CHECK(handler&&cleanup&&filter);
    uint32_t scopes=table+(eh4?16:0),stop=eh4?0xfffffffeu:0xffffffffu;
    if(eh4){
        wr32(cookieptr,cookie);
        wr32(table,0xfffffffeu);wr32(table+4,0);
        wr32(table+8,uint32_t(-40));wr32(table+12,0);
        wr32(outer_reg+16-40,cookie^(outer_reg+16));
    }
    wr32(outer_reg,0xffffffffu);wr32(outer_reg+4,handler);
    wr32(outer_reg+8,eh4?table^cookie:table);wr32(outer_reg+12,2);
    wr32(outer_reg-4,0x12345678u);
    wr32(cpu.fs_base,outer_reg);
    // inner finally -> outer filter -> outermost finally.
    wr32(scopes,stop);wr32(scopes+4,0);wr32(scopes+8,cleanup);
    wr32(scopes+12,0);wr32(scopes+16,filter);wr32(scopes+20,cleanup);
    wr32(scopes+24,1);wr32(scopes+28,0);wr32(scopes+32,cleanup);
    wr32(ssss_seh_record,0xc0000005u);
    uint32_t args3[]={ssss_seh_record,outer_reg,ssss_seh_context,0};
    uint32_t args4[]={cookieptr,filter,ssss_seh_record,outer_reg,ssss_seh_context,0};
    ssss_seh_calls=ssss_seh_filters=0;
    CHECK(guest_call(&cpu,handler,eh4?args4:args3,eh4?6:4)==1);
    CHECK(ssss_seh_filters==1&&ssss_seh_calls==0&&rd32(outer_reg+12)==2);
    CHECK(rd32(outer_reg-4)==0x12345678u);
    wr32(ssss_seh_record+4,2);
    CHECK(guest_call(&cpu,handler,eh4?args4:args3,eh4?6:4)==1);
    CHECK(ssss_seh_calls==2&&ssss_seh_filters==1&&rd32(outer_reg+12)==stop);
    CHECK(guest_call(&cpu,handler,eh4?args4:args3,eh4?6:4)==1);
    CHECK(ssss_seh_calls==2);
    wr32(cpu.fs_base,0xffffffffu);
}
