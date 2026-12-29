from pathlib import Path
import argparse
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("resource-type overlay seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"dx/d3d9.cpp";s=p.read_text()
    s=rep(s,"RES_STUB(Res, GetType)",'''// Return D3DRESOURCETYPE rather than HRESULT.
void Res_GetType(X86*c){
    ComObj*o=com_this_arg(c);
    uint32_t type=0;
    if(o)switch(o->kind){
        case K_D3D9SURFACE:type=1;break;
        case K_D3D9TEXTURE:type=o->caps?5:3;break;
        case K_D3D9VB:type=6;break;
        case K_D3D9IB:type=7;break;
        default:break;
    }
    com_ret(c,type);
}''')
    p.write_text(s)
    p=k/"dx/tests/d3d9_device_tests.cpp";s=p.read_text()
    a="    uint32_t z=rd32(out);CHECK(z!=0);if(z)call_method(z,2);"
    s=rep(s,a,'''    uint32_t z=rd32(out);CHECK(z!=0);
    if(z){CHECK(call_method(z,10)==1);call_method(z,2);}
    CHECK(call_method(dev,23,{4,4,1,0,21,0,out,0})==0);
    uint32_t tex=rd32(out);CHECK(tex!=0);
    if(tex){CHECK(call_method(tex,10)==3);call_method(tex,2);}
    CHECK(call_method(dev,25,{4,1,0,21,0,out,0})==0);
    uint32_t cube=rd32(out);CHECK(cube!=0);
    if(cube){CHECK(call_method(cube,10)==5);call_method(cube,2);}
    CHECK(call_method(dev,26,{64,0,0,0,out,0})==0);
    uint32_t vb=rd32(out);CHECK(vb!=0);
    if(vb){CHECK(call_method(vb,10)==6);call_method(vb,2);}
    CHECK(call_method(dev,27,{64,0,101,0,out,0})==0);
    uint32_t ib=rd32(out);CHECK(ib!=0);
    if(ib){CHECK(call_method(ib,10)==7);call_method(ib,2);}''')
    p.write_text(s)
    print("SSSS_RESOURCE_TYPE_FIX_APPLIED",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path,required=True);main(p.parse_args().kit)
