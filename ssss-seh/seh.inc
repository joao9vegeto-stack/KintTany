
// VC10 x86 SEH3/SEH4 cleanup and filter evaluation. The existing AOT
// dispatcher does not yet supply a live continuation for a selected catch;
// never fake a nonlocal transfer or skip a security-cookie failure.
static uint32_t ssss_seh_stack_word(X86*c,uint32_t base,int32_t off){
    uint32_t p=add(base,off,4,"SEH cookie outside memory");
    uint32_t lo=rd32(c->fs_base+8),hi=rd32(c->fs_base+4);
    if(lo>=hi||hi-lo<4||p<lo||p>hi-4)fail("SEH cookie outside stack",p);
    return p;
}
static void ssss_seh4_validate(X86*c,uint32_t table,uint32_t ebp,uint32_t cookie){
    memory(table,16,"invalid EH4 header");
    for(unsigned i=0;i<2;++i){
        int32_t off=int32_t(rd32(table+i*8)),xoff=int32_t(rd32(table+i*8+4));
        if(i==0&&off==-2)continue;
        if(off==-2)fail("missing EH4 exception cookie",table);
        uint32_t p=ssss_seh_stack_word(c,ebp,off),x=ssss_seh_stack_word(c,ebp,xoff);
        if((rd32(p)^x)!=cookie)fail("EH4 security cookie mismatch",p);
    }
}
static void ssss_seh_handler(X86*c,bool eh4){
    unsigned first=eh4?2:0;
    uint32_t rec=arg(c,first),reg=arg(c,first+1),ctx=arg(c,first+2);
    memory(rec,80,"invalid SEH exception record");
    (void)head(c);registration(c,reg);
    uint32_t lo=rd32(c->fs_base+8),hi=rd32(c->fs_base+4);
    if(hi-lo<20||reg>hi-20||reg<lo+4)fail("SEH frame outside stack",reg);
    memory(reg,20,"invalid SEH frame");
    uint32_t ebp=reg+16,table=rd32(reg+8),cookie=0,header=0;
    int32_t stop=eh4?-2:-1;
    if(eh4){
        uint32_t ptr=arg(c,0),checker=arg(c,1);
        memory(ptr,4,"invalid EH4 cookie pointer");
        if(!checker||(!gm_valid(checker,1)&&!imports_is_trampoline(checker)))fail("invalid EH4 cookie checker",checker);
        cookie=rd32(ptr);header=table^cookie;
        ssss_seh4_validate(c,header,ebp,cookie);
        table=add(header,16,12,"invalid EH4 scope table");
    }
    int32_t level=int32_t(rd32(reg+12));
    SsssScopeEntry entries[256];uint32_t count=0;
    if(!ssss_scope_decode(table,level,stop,entries,count))fail("invalid VC10 SEH scope chain",table);
    uint32_t flags=rd32(rec+4);
    if(flags&0x66u){
        for(uint32_t i=0;i<count;++i){
            const auto&e=entries[i];
            // Commit enclosing scope BEFORE invoking cleanup to prevent reentry.
            wr32(reg+12,uint32_t(e.outer));
            if(!e.filter){
                ++state.unwinding;
                call_funclet(c,e.handler,ebp);
                --state.unwinding;
            }
            if(eh4)ssss_seh4_validate(c,header,ebp,cookie);
        }
        set_eax(c,1);return;
    }
    memory(ctx,0x2cc,"invalid SEH context");
    uint32_t xp=heap_alloc(8,true);
    if(!xp)fail("cannot allocate exception pointers");
    wr32(xp,rec);wr32(xp+4,ctx);
    uint32_t prev=rd32(reg-4);wr32(reg-4,xp);
    for(uint32_t i=0;i<count;++i){
        const auto&e=entries[i];
        if(!e.filter)continue;
        uint32_t saved=c->r[R_EBP];
        c->r[R_EBP]=ebp;
        int32_t result=int32_t(guest_call(c,e.filter,&xp,1));
        c->r[R_EBP]=saved;
        if(eh4)ssss_seh4_validate(c,header,ebp,cookie);
        if(result!=0){
            wr32(reg-4,prev);heap_free(xp);
            if(result<0){set_eax(c,0);return;}
            fail("VC10 SEH selected handler requires live AOT checkpoint",e.handler);
        }
    }
    wr32(reg-4,prev);heap_free(xp);set_eax(c,1);
}
static void ssss_except3(X86*c){ssss_seh_handler(c,false);}
static void ssss_except4(X86*c){ssss_seh_handler(c,true);}
