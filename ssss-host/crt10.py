#!/usr/bin/env python3
"""Complete the supported VC10 startup group from the build 12 device trace."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned CRT10 seam changed: "+a[:120])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/crt_startup.cpp";s=p.read_text()
    s=replace(s,"void empty_(X86 *c) {",(HERE/"crt10.inc").read_text()+"\nvoid empty_(X86 *c) {")
    # Export the registered math callback across CRT translation units.
    s=replace(s,"void register_startup() {",'''uint32_t ssss_vc10_matherr(){
    ssss_reset_startup();return ssss_matherr_callback;
}
void register_startup() {''')
    a='    imports_register(entries, sizeof entries / sizeof entries[0]);'
    entries=[
      ("__set_app_type","ssss_set_app_type"),("_set_app_type","ssss_set_app_type"),
      ("_query_app_type","ssss_get_app_type"),("__setusermatherr","ssss_set_matherr"),
      ("_setusermatherr","ssss_set_matherr"),("_configthreadlocale","ssss_thread_locale"),
      ("_ismbblead","ssss_is_mbblead"),("__dllonexit","ssss_dllonexit"),
      ("_crt_debugger_hook","ssss_crt_debugger_hook"),("_invoke_watson","ssss_crt_watson"),
      ("_purecall","ssss_purecall")]
    s=replace(s,a,a+'\n    const ImportShim vc10[]={\n'+''.join(f'        {{"msvcr100.dll","{n}",ARGC_CDECL,{f}}},\n' for n,f in entries)+'    };\n    imports_register(vc10,sizeof vc10/sizeof vc10[0]);')
    p.write_text(s)
    # Use the actual registered math error callback for the host math shim's
    # already detected domain/singular/overflow errors. Microsoft x86
    # _exception layout uses offsets 0,4,8,16,24 (32 bytes).
    p=k/"runtime/crt_math.cpp";s=p.read_text()
    s=replace(s,"namespace crt {\nnamespace {","namespace crt {\nuint32_t ssss_vc10_matherr();\nnamespace {")
    s=replace(s,"double mark(X86 *c, double result, double a, double b, bool sse, bool zero_divide = false) {",'''double mark(X86 *c, double result, double a, double b, bool sse, bool zero_divide = false, const char *name="math") {''')
    s=replace(s,"    if (sse)\n        c->mxcsr_xor = (sse_mxcsr(c) | status) ^ 0x1f80u;",'''    if(status){
        uint32_t fn=ssss_vc10_matherr();
        if(fn){
            uint32_t cell=heap_alloc(96,true);
            if(!cell)fail("matherr record allocation failed");
            wr32(cell,status==1?1:status==4?2:3);
            wr32(cell+4,cell+32);
            std::memcpy(gm_ptr(cell+8),&a,8);
            std::memcpy(gm_ptr(cell+16),&b,8);
            std::memcpy(gm_ptr(cell+24),&result,8);
            std::memcpy(gm_ptr(cell+32),name,std::strlen(name)+1);
            uint32_t handled=guest_call(c,fn,cell);
            if(handled)std::memcpy(&result,gm_ptr(cell+24),8);
            heap_free(cell);
        }
    }
    if (sse)
        c->mxcsr_xor = (sse_mxcsr(c) | status) ^ 0x1f80u;''')
    s=replace(s,"    double output = mark(c, compute(Op, input), input, 0, SSE, zero_divide);",'''    static const char*const names[]={"fabs","acos","asin","atan","ceil","cos","cosh","exp","floor","log","log10","sin","sinh","sqrt","tan","tanh","_logb"};
    double output = mark(c, compute(Op, input), input, 0, SSE, zero_divide,names[unsigned(Op)]);''')
    s=replace(s,"    result<Single, SSE>(c, mark(c, compute(Op, a, b), a, b, SSE));",'''    static const char*const names[]={"atan2","pow","fmod","_hypot","_copysign","_nextafter"};
    result<Single, SSE>(c, mark(c, compute(Op, a, b), a, b, SSE,false,names[unsigned(Op)]));''')
    s=replace(s,"mark(c, std::ldexp(value, exponent), value, exponent, false)","mark(c, std::ldexp(value, exponent), value, exponent, false,false,\"ldexp\")")
    p.write_text(s)
    p=HERE/"audit.cpp";s=p.read_text()
    s=replace(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"crt10-abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    p.write_text(s)
    print("SSSS_CRT10_STARTUP_APPLIED; no unverified exception-handler substitution",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
