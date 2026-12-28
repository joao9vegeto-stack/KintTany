// ID3DXConstantTable, D3DX9_43 x86 COM layout.
// Top-level reflection and flat float scalar/vector/matrix constants.
// Unsupported nested struct/member setters and integer/bool register writes
// fail explicitly (the underlying D3D9 host does not implement I/B registers).
static_assert(K_SSSS_CTAB<64,"COM kind mask exhausted");
struct SsssCtEntry {
    ssss::ctab::Constant c;
    uint32_t name=0,handle=0;
};
struct SsssCt {
    uint32_t raw=0,size=0,creator=0,version=0;
    std::vector<SsssCtEntry> entries;
};
static std::map<uint32_t,SsssCt> ssss_ctables;
static uint64_t ssss_ct_gen=~uint64_t(0);
static void ssss_ct_reset(){
    auto gen=mem_generation();
    if(gen!=ssss_ct_gen){ssss_ctables.clear();ssss_ct_gen=gen;}
}
static SsssCt* ssss_ct(X86*c){
    ssss_ct_reset();
    auto*o=com_this_arg(c,IF_SSSS_CTAB);
    if(!o)return nullptr;
    auto i=ssss_ctables.find(o->id);return i==ssss_ctables.end()?nullptr:&i->second;
}
static void ssss_ct_destroy(ComObj*o){
    ssss_ct_reset();auto i=ssss_ctables.find(o->id);
    if(i!=ssss_ctables.end()){heap_free(i->second.raw);ssss_ctables.erase(i);}
}
static SsssCtEntry* ssss_ct_entry(SsssCt*t,uint32_t h){
    if(!t||!h)return nullptr;
    for(auto&e:t->entries)if(e.handle==h)return &e;
    // D3DXHANDLE can also be a name (legacy 32-bit convention).
    if(!ssss_dx_range(h,1))return nullptr;
    auto name=gm_str(h,4096);
    for(auto&e:t->entries)if(e.c.name==name)return &e;
    return nullptr;
}
static void ssss_ct_ptr(X86*c){auto*t=ssss_ct(c);set_eax(c,t?t->raw:0);}
static void ssss_ct_size(X86*c){auto*t=ssss_ct(c);set_eax(c,t?t->size:0);}
static void ssss_ct_desc(X86*c){
    auto*t=ssss_ct(c);uint32_t p=arg(c,1);
    if(!t||!ssss_dx_range(p,12)){set_eax(c,ssss_invalid);return;}
    wr32(p,t->creator);wr32(p+4,t->version);wr32(p+8,uint32_t(t->entries.size()));set_eax(c,0);
}
static void ssss_ct_cdesc(X86*c){
    auto*t=ssss_ct(c);auto*e=ssss_ct_entry(t,arg(c,1));uint32_t p=arg(c,2),n=arg(c,3);
    if(!e||!ssss_dx_range(p,48)||(n&&!ssss_dx_range(n,4))){set_eax(c,ssss_invalid);return;}
    const auto&a=e->c;const auto&k=a.type;
    const uint32_t fields[]={e->name,a.regset,a.index,a.count,k.cls,k.kind,k.rows,k.columns,k.elements,uint32_t(k.members.size()),k.logical_bytes,a.default_offset?t->raw+a.default_offset:0};
    for(unsigned j=0;j<12;++j)wr32(p+4*j,fields[j]);
    if(n)wr32(n,1);set_eax(c,0);
}
static void ssss_ct_sampler(X86*c){auto*e=ssss_ct_entry(ssss_ct(c),arg(c,1));set_eax(c,e&&e->c.regset==3?e->c.index:UINT32_MAX);}
static void ssss_ct_index(X86*c){
    auto*t=ssss_ct(c);uint32_t i=arg(c,2);
    set_eax(c,t&&!arg(c,1)&&i<t->entries.size()?t->entries[i].handle:0);
}
static void ssss_ct_name(X86*c){
    auto*t=ssss_ct(c);auto*e=!arg(c,1)?ssss_ct_entry(t,arg(c,2)):nullptr;
    set_eax(c,e?e->handle:0);
}
static void ssss_ct_element(X86*c){
    auto*e=ssss_ct_entry(ssss_ct(c),arg(c,1));
    // A single-element constant has its own handle. No fabricated child
    // handles for arrays/structs until register packing is fully implemented.
    set_eax(c,e&&e->c.type.elements==1&&!arg(c,2)?e->handle:0);
}
static uint32_t ssss_ct_write(SsssCt*t,ComObj*d,const ssss::ctab::Constant&a,const std::vector<uint32_t>&bits){
    if(!t||!d||d->kind!=K_D3D9DEVICE||d->d3d_version!=9||a.regset!=2)return ssss_unavailable;
    bool vertex=(t->version>>16)==0xfffe;
    unsigned maxreg=vertex?256:32;
    if(bits.size()!=size_t(a.count)*4||uint32_t(a.index)+a.count>maxreg)return ssss_invalid;
    auto&pl=d9_pipeline(d->id);
    for(unsigned i=0;i<a.count;++i)for(unsigned k=0;k<4;++k){
        float f;uint32_t u=bits[i*4+k];memcpy(&f,&u,4);
        if(vertex)pl.vconst[a.index+i][k]=f;else pl.pconst[a.index+i][k]=f;
    }
    if(vertex)pl.vconst_serial=d9_const_serial();else pl.pconst_serial=d9_const_serial();
    return 0;
}
static uint32_t ssss_ct_pack(SsssCt*t,ComObj*d,SsssCtEntry*e,const std::vector<uint32_t>&values){
    if(!e)return ssss_invalid;
    const auto&a=e->c;const auto&k=a.type;
    if(a.regset!=2||k.kind!=3||k.cls>3||!k.members.empty())return ssss_unavailable;
    unsigned rows=k.rows,cols=k.columns,elems=k.elements;
    unsigned regs=k.cls==2?rows:k.cls==3?cols:1;
    if(values.size()!=size_t(rows)*cols*elems||a.count!=regs*elems)return ssss_invalid;
    std::vector<uint32_t> packed(a.count*4,0);
    for(unsigned j=0;j<elems;++j)for(unsigned r=0;r<rows;++r)for(unsigned c=0;c<cols;++c){
        unsigned index=k.cls==2?r*4+c:k.cls==3?c*4+r:c;
        packed[j*regs*4+index]=values[j*rows*cols+r*cols+c];
    }
    return ssss_ct_write(t,d,a,packed);
}
static void ssss_ct_defaults(X86*c){
    auto*t=ssss_ct(c);auto*d=com_this(arg(c,1),IF_D3DDEVICE9);
    if(!t||!d){set_eax(c,ssss_invalid);return;}
    // Validate every default before modifying the pipeline.
    for(auto&e:t->entries){
        const auto&a=e.c;if(!a.default_offset)continue;
        if(a.regset!=2||uint64_t(a.default_offset)+uint64_t(a.count)*16>t->size||
           uint32_t(a.index)+a.count>((t->version>>16)==0xfffe?256u:32u)){set_eax(c,ssss_unavailable);return;}
    }
    for(auto&e:t->entries){
        const auto&a=e.c;if(!a.default_offset)continue;
        std::vector<uint32_t> bits(a.count*4);
        for(unsigned i=0;i<bits.size();++i)bits[i]=rd32(t->raw+a.default_offset+4*i);
        uint32_t hr=ssss_ct_write(t,d,a,bits);if(hr){set_eax(c,hr);return;}
    }
    set_eax(c,0);
}
enum class SsssCtMode { Raw, Float, Floats, Vector, Vectors, Matrix, Matrices, Transpose, Transposes, MatrixPtrs, TransposePtrs };
template<SsssCtMode M> static void ssss_ct_set(X86*c){
    auto*t=ssss_ct(c);auto*d=com_this(arg(c,1),IF_D3DDEVICE9);auto*e=ssss_ct_entry(t,arg(c,2));
    if(!t||!d||!e){set_eax(c,ssss_invalid);return;}
    const auto&k=e->c.type;
    if(k.cls>3||k.kind!=3||e->c.regset!=2){set_eax(c,ssss_unavailable);return;}
    size_t count=size_t(k.rows)*k.columns*k.elements;
    if(count>4096){set_eax(c,ssss_unavailable);return;}
    std::vector<uint32_t> values;
    uint32_t p=arg(c,3);
    if constexpr(M==SsssCtMode::Float){
        if(count!=1){set_eax(c,ssss_invalid);return;}values.push_back(p);
    }else if constexpr(M==SsssCtMode::Raw||M==SsssCtMode::Floats){
        uint32_t n=arg(c,4);
        if(n!=(M==SsssCtMode::Raw?count*4:count)||!ssss_dx_range(p,count*4)){set_eax(c,ssss_invalid);return;}
        for(unsigned i=0;i<count;++i)values.push_back(rd32(p+4*i));
    }else if constexpr(M==SsssCtMode::Vector||M==SsssCtMode::Vectors){
        unsigned n=M==SsssCtMode::Vector?1:arg(c,4);
        if(k.cls>1||k.rows!=1||n!=k.elements||!ssss_dx_range(p,uint64_t(n)*16)){set_eax(c,ssss_invalid);return;}
        for(unsigned i=0;i<n;++i)for(unsigned j=0;j<k.columns;++j)values.push_back(rd32(p+16*i+4*j));
    }else{
        constexpr bool single=M==SsssCtMode::Matrix||M==SsssCtMode::Transpose;
        constexpr bool ptr=M==SsssCtMode::MatrixPtrs||M==SsssCtMode::TransposePtrs;
        constexpr bool transpose=M==SsssCtMode::Transpose||M==SsssCtMode::Transposes||M==SsssCtMode::TransposePtrs;
        unsigned n=single?1:arg(c,4);
        if(k.cls<2||n!=k.elements||!ssss_dx_range(p,uint64_t(n)*(ptr?4:64))){set_eax(c,ssss_invalid);return;}
        for(unsigned i=0;i<n;++i){
            uint32_t q=ptr?rd32(p+4*i):p+64*i;
            if(!ssss_dx_range(q,64)){set_eax(c,ssss_invalid);return;}
            for(unsigned r=0;r<k.rows;++r)for(unsigned col=0;col<k.columns;++col)
                values.push_back(rd32(q+4*(transpose?col*4+r:r*4+col)));
        }
    }
    set_eax(c,ssss_ct_pack(t,d,e,values));
}
static void ssss_ct_unsupported(X86*c){set_eax(c,ssss_unavailable);}
static const ComMethod ssss_ct_methods[]={
    {"QueryInterface",3,com_QueryInterface},{"AddRef",1,com_AddRef},{"Release",1,com_Release},
    {"GetBufferPointer",1,ssss_ct_ptr},{"GetBufferSize",1,ssss_ct_size},{"GetDesc",2,ssss_ct_desc},
    {"GetConstantDesc",4,ssss_ct_cdesc},{"GetSamplerIndex",2,ssss_ct_sampler},{"GetConstant",3,ssss_ct_index},
    {"GetConstantByName",3,ssss_ct_name},{"GetConstantElement",3,ssss_ct_element},{"SetDefaults",2,ssss_ct_defaults},
    {"SetValue",5,ssss_ct_set<SsssCtMode::Raw>},{"SetBool",4,ssss_ct_unsupported},{"SetBoolArray",5,ssss_ct_unsupported},
    {"SetInt",4,ssss_ct_unsupported},{"SetIntArray",5,ssss_ct_unsupported},{"SetFloat",4,ssss_ct_set<SsssCtMode::Float>},
    {"SetFloatArray",5,ssss_ct_set<SsssCtMode::Floats>},{"SetVector",4,ssss_ct_set<SsssCtMode::Vector>},
    {"SetVectorArray",5,ssss_ct_set<SsssCtMode::Vectors>},{"SetMatrix",4,ssss_ct_set<SsssCtMode::Matrix>},
    {"SetMatrixArray",5,ssss_ct_set<SsssCtMode::Matrices>},{"SetMatrixPointerArray",5,ssss_ct_set<SsssCtMode::MatrixPtrs>},
    {"SetMatrixTranspose",4,ssss_ct_set<SsssCtMode::Transpose>},{"SetMatrixTransposeArray",5,ssss_ct_set<SsssCtMode::Transposes>},
    {"SetMatrixTransposePointerArray",5,ssss_ct_set<SsssCtMode::TransposePtrs>}
};
static void ssss_ct_register(){
    com_define(IF_SSSS_CTAB,"d3dx9_43.dll","ID3DXConstantTable",ssss_ct_methods,std::size(ssss_ct_methods));
    com_bind(IF_SSSS_CTAB,K_SSSS_CTAB);com_set_destructor(K_SSSS_CTAB,ssss_ct_destroy);
    const uint8_t iid[]={0x90,0x31,0xca,0x9d,0xb9,0x38,0xc3,0x4f,0x92,0xe3,0x39,0xc6,0xdd,0xfb,0x35,0x8b};
    com_register_iid(IF_SSSS_CTAB,iid);
}
static void ssss_get_ctab(X86*c){
    ssss_ct_reset();uint32_t src=arg(c,0),flags=arg(c,1),out=arg(c,2);
    if(!ssss_dx_range(out,4)){set_eax(c,ssss_invalid);return;}
    wr32(out,0);
    if(flags&~0x20000u||!ssss_dx_range(src,8)){set_eax(c,ssss_invalid);return;}
    size_t extent=0,available=std::min<uint64_t>(uint64_t(GUEST_SIZE)-src,1024u*1024u);
    if(!d9sh::bytecode_extent(gm_ptr(src),available,&extent,nullptr)){set_eax(c,ssss_badimage);return;}
    uint32_t version=rd32(src),raw=0,size=0;
    for(size_t at=1;at<extent/4;){
        uint32_t tok=rd32(src+uint32_t(at*4));size_t n=d9sh::instruction_words(version,tok);
        if(!n||n>extent/4-at){set_eax(c,ssss_badimage);return;}
        if((tok&0xffff)==0xfffe&&n>=9&&rd32(src+uint32_t((at+1)*4))==0x42415443){
            raw=src+uint32_t((at+2)*4);size=uint32_t((n-2)*4);break;
        }
        at+=n;
    }
    if(!raw){set_eax(c,ssss_badimage);return;}
    try{
        auto table=ssss::ctab::Reader(gm_ptr(raw),size).read();
        if(table.version!=version){set_eax(c,ssss_badimage);return;}
        size_t total=size+table.creator.size()+1;
        for(auto&e:table.constants)total+=e.name.size()+1;
        if(total>2u*1024u*1024u){set_eax(c,ssss_badimage);return;}
        uint32_t p=heap_alloc(uint32_t(total),true);
        if(!p){set_eax(c,0x8007000eu);return;}
        SsssCt t;t.raw=p;t.size=size;t.version=version;
        memcpy(gm_ptr(p),gm_ptr(raw),size);uint32_t next=p+size;t.creator=next;
        memcpy(gm_ptr(next),table.creator.c_str(),table.creator.size()+1);next+=uint32_t(table.creator.size()+1);
        for(auto&e:table.constants){
            memcpy(gm_ptr(next),e.name.c_str(),e.name.size()+1);
            uint32_t name=next;next+=uint32_t(e.name.size()+1);
            t.entries.push_back({std::move(e),name,name});
        }
        auto*o=com_new(K_SSSS_CTAB);
        if(!o){heap_free(p);set_eax(c,0x8007000eu);return;}
        ssss_ctables.emplace(o->id,std::move(t));
        uint32_t view=com_view(o,IF_SSSS_CTAB);
        if(!view){com_release(o);set_eax(c,0x8007000eu);return;}
        wr32(out,view);set_eax(c,0);
    }catch(const std::exception&){set_eax(c,ssss_badimage);}
}
