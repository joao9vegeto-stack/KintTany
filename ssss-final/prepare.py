#!/usr/bin/env python3
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Remaining ABI seam: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    s=rep(s,"    H_STD\n};","    H_STD,\n    H_PROCESS\n};")
    s=rep(s,"    HKind kind = H_NONE;","    HKind kind = H_NONE;\n    uint32_t process_access = 0;")
    s=rep(s,"    case H_THREAD:\n        return o->exit_code != 0x103; // signalled once it ends","    case H_PROCESS:\n        return false;\n    case H_THREAD:\n        return o->exit_code != 0x103; // signalled once it ends")
    a='''        if (!handle_any(handles_[i])) {
            set_last_error(ERROR_INVALID_HANDLE_);
            return 0xffffffffu;
        }'''
    s=rep(s,a,a+'''
        if(auto*o=handle_get(handles_[i],H_PROCESS);o&&!(o->process_access&0x100000u)){
            set_last_error(5);return 0xffffffffu;
        }''')
    a="const ImportShim g_kernel32_shims[] = {"
    s=rep(s,a,(H/"kernel.inc").read_text()+"\n"+a+'''
    {"kernel32.dll","OpenProcess",3,ssss_open_process},
    {"kernel32.dll","SetThreadExecutionState",1,ssss_execution_state},''')
    p.write_text(s)
    p=k/"runtime/misc.cpp";s=p.read_text()
    a="const ImportShim g_misc_shims[] = {"
    s=rep(s,a,(H/"com.inc").read_text()+"\n"+a+'\n    {"ole32.dll","CoSetProxyBlanket",8,ssss_proxy_blanket},')
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a="void typeinfo_vtable(uint32_t table) {"
    s=rep(s,a,(H/"eh.inc").read_text()+"\n"+a)
    a='        {"msvcr80.dll", "_CxxThrowException", 2, throw_exception},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","_CxxThrowException",2,throw_exception},
        {"msvcr100.dll","__CxxFrameHandler3",ARGC_CDECL,frame_handler3},
        {"msvcr100.dll","__RTDynamicCast",ARGC_CDECL,ssss_dynamic_cast},
        {"msvcp100.dll","?_Xlength_error@std@@YAXPBD@Z",ARGC_CDECL,ssss_named_throw<0>},
        {"msvcp100.dll","?_Xout_of_range@std@@YAXPBD@Z",ARGC_CDECL,ssss_named_throw<1>},''')
    p.write_text(s)
    p=k/"runtime/tests/msvc_eh_tests.cpp";s=p.read_text()
    s=rep(s,'throw_fn = imports_resolve("msvcr80.dll", "_CxxThrowException");','throw_fn = imports_resolve("msvcr100.dll", "_CxxThrowException");')
    s=rep(s,'wr32(slot, imports_resolve("msvcr80.dll", "__CxxFrameHandler3"));','wr32(slot, imports_resolve("msvcr100.dll", "__CxxFrameHandler3"));')
    a="static void nested(bool rethrow, bool fresh = false) {"
    s=rep(s,a,(H/"named-test.inc").read_text()+"\n"+a)
    s=rep(s,"    crt_string_exception();","    crt_string_exception();\n    ssss_named_test(true);ssss_named_test(false);")
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a="static uint32_t ssss_test_fill_target=0;"
    s=rep(s,a,(H/"test-hooks.inc").read_text()+"\n"+a)
    a="    if(!ssss_test_fill_target||target!=ssss_test_fill_target)return 0;"
    s=rep(s,a,'''    if(!(ssss_test_fill_target&&target==ssss_test_fill_target)&&
       !(ssss_qi_target&&target==ssss_qi_target)&&
       !(ssss_set_target&&target==ssss_set_target)&&
       !(ssss_release_target&&target==ssss_release_target))return 0;''')
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    p=ROOT/"ssss-host/integrate.py";s=p.read_text()
    a='        run(["ctest","--test-dir",str(b),"-R","^launcher_tests$","--output-on-failure"],cwd=K)'
    s=rep(s,a,a+'''
        print("Validate VC10 exception exports on live translated checkpoints",flush=True)
        run(["cmake","--build",str(b),"--config","Release","--target","msvc_eh_tests","--parallel","4"],cwd=K)
        run(["ctest","--test-dir",str(b),"-R","^msvc_eh_tests$","--output-on-failure","-V"],cwd=K)''')
    p.write_text(s)
    print("SSSS_FINAL_APPLIED: 8 additional direct imports, integrated object family, real EH fixture",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
