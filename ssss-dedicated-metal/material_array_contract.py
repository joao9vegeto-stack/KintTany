"""Repair flat float array writes after reflection, preserving untouched registers.
Wine 10.0 shader.c set_scalar_array / set_vector_array / set_matrix_array.
Do not invent nonzero constants or override game-authored material values."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Material array seam changed: "+a[:140])
    return s.replace(a,b)
def apply(k):
    shutil.copyfile(H/"material-pack.h",k/"dx/ssss_material_pack.h")
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s='#include "ssss_material_pack.h"\n'+s
    a='''    unsigned rows=k.rows,cols=k.columns,elems=k.elements;
    unsigned regs=k.cls==2?rows:k.cls==3?cols:1;
    if(values.size()!=size_t(rows)*cols*elems||a.count!=regs*elems)return ssss_invalid;
    std::vector<uint32_t> packed(a.count*4,0);
    for(unsigned j=0;j<elems;++j)for(unsigned r=0;r<rows;++r)for(unsigned c=0;c<cols;++c){
        unsigned index=k.cls==2?r*4+c:k.cls==3?c*4+r:c;
        packed[j*regs*4+index]=values[j*rows*cols+r*cols+c];
    }
    return ssss_ct_write(t,d,a,packed);'''
    b=r'''    std::vector<uint32_t> packed;
    if(!ssss_material::pack(k.cls,k.rows,k.columns,k.elements,a.count,values,packed))return ssss_invalid;
    // Inactive elements are legitimate reflection handles, but write no registers.
    if(packed.empty())return 0;
    auto actual=a;actual.count=uint16_t(packed.size()/4);
    uint32_t hr=ssss_ct_write(t,d,actual,packed);
#if !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
    static thread_local unsigned observed=0;
    if(observed<2048&&k.elements>1){
        ++observed;
        fprintf(stderr,"SSSS_CT_MATERIAL_WRITE name=%s declared=%u active=%u written=%u hr=%08x\n",
            a.name.c_str(),unsigned(k.elements),unsigned(a.count),unsigned(actual.count),hr);
    }
#endif
    return hr;'''
    s=rep(s,a,b)
    s=rep(s,'''        uint32_t n=arg(c,4);
        if(n!=(M==SsssCtMode::Raw?count*4:count)||!ssss_dx_range(p,count*4)){set_eax(c,ssss_invalid);return;}
        for(unsigned i=0;i<count;++i)values.push_back(rd32(p+4*i));''','''        uint32_t n=arg(c,4);
        if constexpr(M==SsssCtMode::Raw)n/=4;
        const size_t unit=size_t(k.rows)*k.columns;
        if(n&&n<unit){set_eax(c,ssss_invalid);return;}
        size_t take=std::min<size_t>(count,n);take-=take%unit;
        if(take&&!ssss_dx_range(p,take*4)){set_eax(c,ssss_invalid);return;}
        for(unsigned i=0;i<take;++i)values.push_back(rd32(p+4*i));''')
    s=rep(s,'''        unsigned n=M==SsssCtMode::Vector?1:arg(c,4);
        if(k.cls>1||k.rows!=1||n!=k.elements||!ssss_dx_range(p,uint64_t(n)*16)){set_eax(c,ssss_invalid);return;}''','''        unsigned n=std::min<unsigned>(k.elements,M==SsssCtMode::Vector?1:arg(c,4));
        if(k.cls>1||k.rows!=1||(n&&!ssss_dx_range(p,uint64_t(n)*16))){set_eax(c,ssss_invalid);return;}''')
    s=rep(s,'''        unsigned n=single?1:arg(c,4);
        if(k.cls<2||n!=k.elements||!ssss_dx_range(p,uint64_t(n)*(ptr?4:64))){set_eax(c,ssss_invalid);return;}''','''        unsigned n=std::min<unsigned>(k.elements,single?1:arg(c,4));
        if(k.cls<2||(n&&!ssss_dx_range(p,uint64_t(n)*(ptr?4:64)))){set_eax(c,ssss_invalid);return;}''')
    p.write_text(s)
    print("SSSS_CT_MATERIAL_ARRAY_WRITE_READY",flush=True)
