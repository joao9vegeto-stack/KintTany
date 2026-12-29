
// DROPFILES is a 20-byte x86 structure followed by a bounded multistring.
// This is guest heap memory, not a host filename or host file handle.
// No actual file drop is synthesized and no host filesystem access occurs.
struct SsssDrop{
    uint32_t base=0;
    bool wide=false,nonclient=false;
    uint32_t x=0,y=0;
    std::vector<std::pair<uint32_t,uint32_t>> names;
};
static bool ssss_drop_parse(uint32_t p,SsssDrop& d){
    if(p<0x10000u||!heap_owns(p))return false;
    const uint32_t size=heap_size(p);
    if(size<22||size>1024u*1024u||!gm_valid(p,size))return false;
    uint32_t at=rd32(p);d.base=p;d.x=rd32(p+4);d.y=rd32(p+8);
    d.nonclient=rd32(p+12)!=0;d.wide=rd32(p+16)!=0;
    const uint32_t u=d.wide?2:1;
    if(at<20||at>size-2*u||at%u)return false;
    auto read=[&](uint32_t q){return d.wide?uint32_t(rd16(p+q)):uint32_t(rd8(p+q));};
    while(at<=size-u){
        if(!read(at)){
            if(d.names.empty()&&(at>size-2*u||read(at+u)))return false;
            return true;
        }
        if(d.names.size()>=4096)return false;
        uint32_t start=at;
        while(at<=size-u&&read(at))at+=u;
        if(at>size-u||at==start)return false;
        d.names.emplace_back(p+start,(at-start)/u);
        at+=u;
    }
    return false;
}
static void ssss_drag_point(X86*c){
    SsssDrop d;uint32_t out=arg(c,1);
    if(!ssss_drop_parse(arg(c,0),d)||out<0x10000u||!gm_valid(out,8)){
        set_last_error(6);set_eax(c,0);return;
    }
    wr32(out,d.x);wr32(out+4,d.y);set_eax(c,!d.nonclient);
}
static void ssss_drag_finish(X86*c){
    SsssDrop d;uint32_t p=arg(c,0);
    if(!ssss_drop_parse(p,d)){set_last_error(6);return;}
    heap_free(p);
}
template<bool Wide> static void ssss_drag_file(X86*c){
    SsssDrop d;uint32_t i=arg(c,1),out=arg(c,2),cap=arg(c,3);
    if(!ssss_drop_parse(arg(c,0),d)){set_last_error(6);set_eax(c,0);return;}
    if(i==UINT32_MAX){set_eax(c,uint32_t(d.names.size()));return;}
    if(i>=d.names.size()){set_eax(c,0);return;}
    if(out&&cap&&(out<0x10000u||cap>1024u*1024u||!gm_valid(out,cap*(Wide?2u:1u)))){
        set_last_error(87);set_eax(c,0);return;
    }
    const auto name=d.names[i];
    if constexpr(Wide){
        std::vector<uint16_t> units;
        if(d.wide){units.reserve(name.second);for(uint32_t j=0;j<name.second;++j)units.push_back(rd16(name.first+2*j));}
        else{
            // Match the pinned runtime's UTF-8 ANSI convention, not a
            // claimed complete Windows codepage implementation.
            auto s=gm_str(name.first,name.second);
            uint32_t tmp=heap_alloc(uint32_t((s.size()+1)*2),true);
            if(!tmp){set_last_error(8);set_eax(c,0);return;}
            uint32_t n=gm_put_wstr(tmp,s,uint32_t(s.size()+1));units.reserve(n);
            for(uint32_t j=0;j<n;++j)units.push_back(rd16(tmp+2*j));
            heap_free(tmp);
        }
        if(!out){set_eax(c,uint32_t(units.size()));return;}
        if(!cap){set_eax(c,0);return;}
        uint32_t n=std::min<uint32_t>(uint32_t(units.size()),cap-1);
        for(uint32_t j=0;j<n;++j)wr16(out+2*j,units[j]);
        wr16(out+2*n,0);set_eax(c,n);
    }else{
        auto s=d.wide?gm_wstr(name.first,name.second):gm_str(name.first,name.second);
        if(!out){set_eax(c,uint32_t(s.size()));return;}
        if(!cap){set_eax(c,0);return;}
        uint32_t n=std::min<uint32_t>(uint32_t(s.size()),cap-1);
        memcpy(gm_ptr(out),s.data(),n);wr8(out+n,0);set_eax(c,n);
    }
}
