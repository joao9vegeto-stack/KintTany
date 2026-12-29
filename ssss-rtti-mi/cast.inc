// VC10 x86 RTTI, nonvirtual hierarchies. No native host C++ pointer casts.
static void ssss_dynamic_cast(X86*c){
    const uint32_t vf=arg(c,0),src=arg(c,2),dst=arg(c,3),isref=arg(c,4);
    auto miss=[&](){if(isref)fail("VC10 failed reference cast requires bad_cast",vf);set_eax(c,0);};
    if(!vf){miss();return;}
    memory(vf,4,"invalid dynamic_cast vfptr");
    const uint32_t col=rd32(add(rd32(vf),-4,4,"invalid dynamic_cast locator pointer"));
    memory(col,20,"invalid dynamic_cast locator");
    if(rd32(col)!=0||rd32(col+8)||rd32(col+4)>INT32_MAX)fail("unsupported RTTI construction locator",col);
    const uint32_t complete=add(vf,-int32_t(rd32(col+4)),1,"invalid complete object");
    const uint32_t hier=rd32(col+16);
    memory(hier,16,"invalid RTTI hierarchy");
    const uint32_t flags=rd32(hier+4),n=rd32(hier+8),arr=rd32(hier+12);
    if(rd32(hier)||flags&~7u||flags&2u)fail("unsupported virtual RTTI hierarchy",hier);
    if(!n||n>MAX_TYPES)fail("invalid RTTI base count",hier);
    memory(arr,n*4,"invalid RTTI base array");
    const int32_t delta=int32_t(arg(c,1));
    if(delta==INT32_MIN)fail("invalid RTTI vf displacement",vf);
    const uint32_t obj=add(vf,-delta,1,"invalid RTTI source pointer");
    const char *source=type_name(src),*target=type_name(dst);
    struct Node {uint32_t desc,at,end,attr;const char *name;};
    std::vector<Node> nodes;
    std::vector<uint32_t> parents;
    for(uint32_t i=0;i<n;++i){
        const uint32_t d=rd32(arr+4*i);
        memory(d,24,"invalid RTTI base descriptor");
        uint32_t count=rd32(d+4),attr=rd32(d+20);
        if(count>=n-i||attr&~0x7fu||int32_t(rd32(d+12))!=-1||attr&0x10u)
            fail("unsupported or malformed nonvirtual RTTI descriptor",d);
        while(!parents.empty()&&i>nodes[parents.back()].end)parents.pop_back();
        if((i==0&&count!=n-1)||(i&&parents.empty())||
           (!parents.empty()&&i+count>nodes[parents.back()].end))
            fail("malformed RTTI subtree",d);
        nodes.push_back({d,adjust(complete,d+8),i+count,attr,type_name(rd32(d))});
        parents.push_back(i);
    }
    if(nodes[0].at!=complete||std::strcmp(nodes[0].name,type_name(rd32(col+12))))
        fail("inconsistent RTTI root",hier);
    // A source must match its actual type AND subobject address. Identical
    // type names at different offsets are separate nonvirtual instances.
    std::vector<uint32_t> sources,targets;
    for(uint32_t i=0;i<n;++i){
        if(nodes[i].at==obj&&!std::strcmp(nodes[i].name,source))sources.push_back(i);
        if(!std::strcmp(nodes[i].name,target))targets.push_back(i);
    }
    if(sources.size()!=1||targets.empty()){miss();return;}
    const uint32_t si=sources.front();
    // First resolve an enclosing target using the source visibility relative
    // to that target, not just its visibility in the whole object.
    for(uint32_t ti:targets){
        if(ti>si||si>nodes[ti].end)continue;
        uint32_t attr=nodes[si].attr;
        if(ti!=0&&(nodes[ti].attr&0x40u)){
            memory(nodes[ti].desc,28,"truncated nested RTTI descriptor");
            uint32_t sub=rd32(nodes[ti].desc+24);
            memory(sub,16,"invalid nested RTTI hierarchy");
            uint32_t cn=rd32(sub+8),ca=rd32(sub+12);
            if(rd32(sub)||rd32(sub+4)&2u||cn!=nodes[ti].end-ti+1)
                fail("inconsistent nested RTTI hierarchy",sub);
            memory(ca,cn*4,"invalid nested RTTI base array");
            uint32_t sd=rd32(ca+4*(si-ti));
            memory(sd,24,"invalid relative RTTI descriptor");
            if(std::strcmp(type_name(rd32(sd)),source))
                fail("inconsistent nested RTTI source",sd);
            attr=rd32(sd+20);
        }else if(ti!=0&&ti!=si){
            // Older descriptors without a nested hierarchy: conservative
            // visibility check rather than accepting unproved private casts.
            attr=nodes[si].attr;
        }
        if(attr&0xdu){miss();return;}
        set_eax(c,nodes[ti].at);return;
    }
    // Cross-cast and runtime-checked up-cast: both ends must be public in
    // the complete object, and the target must be unique.
    if((nodes[si].attr&0xdu)||targets.size()!=1||
       (nodes[targets.front()].attr&0xfu)){miss();return;}
    set_eax(c,nodes[targets.front()].at);
}
