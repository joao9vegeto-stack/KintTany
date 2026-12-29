#!/usr/bin/env python3
import argparse,pathlib,shutil
H=pathlib.Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Type name seam: "+a[:100])
    return s.replace(a,b,1)

def prepare_translator(k):
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a="    std::vector<Boundary> seh_callbacks;"
    s=rep(s,a,a+'''
    // Guest CPU identity, not process-global or host CRT state.
    std::map<X86*,uint32_t> ssss_translators;
    std::vector<Boundary> ssss_translator_callbacks;''')
    # Authorize only a chain of explicitly marked SEH dispatcher callbacks,
    # not arbitrary nested guest calls.
    a='''        for (const auto &boundary : state.seh_callbacks) {
            if (boundary.cpu != c || boundary.depth != depth)
                continue;
            if (f->callback_depth + 1 == depth)
                own_callback = true;
            for (Catch *h : state.catches)
                if (h->frame->cpu == c && h->callback_depth + 1 == depth &&
                    h->frame->callback_depth == f->callback_depth)
                    own_callback = true;
        }'''
    s=rep(s,a,'''        uint32_t boundary_depth=depth;
        while (boundary_depth>f->callback_depth) {
            bool owned=false;
            for (const auto &boundary : state.seh_callbacks)
                if (boundary.cpu==c && boundary.depth==boundary_depth) owned=true;
            if (!owned) break;
            --boundary_depth;
        }
        if (boundary_depth==f->callback_depth) own_callback=true;
        for (Catch *h : state.catches)
            if (h->frame->cpu==c && h->callback_depth==boundary_depth &&
                h->frame->callback_depth==f->callback_depth)
                own_callback=true;''')
    a="void frame_handler3(X86 *c) {"
    s=rep(s,a,'''// VC10 _set_se_translator: registration is per guest CPU, and the callback
// executes only during an actual asynchronous exception search. No native
// signal handler, host exception object, or synthetic success response.
void ssss_set_se_translator(X86 *c) {
    uint32_t next=arg(c,0),prev=0;
    auto it=state.ssss_translators.find(c);
    if(it!=state.ssss_translators.end())prev=it->second;
    if(next)state.ssss_translators[c]=next;
    else state.ssss_translators.erase(c);
    set_eax(c,prev);
}
void ssss_translate_seh(X86*c,uint32_t record,uint32_t context,uint32_t info) {
    uint32_t callback=0;
    {
        auto it=state.ssss_translators.find(c);
        if(it==state.ssss_translators.end())return;
        callback=it->second;
    }
    // /EHs frames do not translate asynchronous structured exceptions.
    if ((rd32(info)&0x1fffffffu)==0x19930522u && (rd32(info+32)&1u))return;
    if(state.unwinding || (rd32(record+4)&0x66u))return;
    uint32_t depth=recomp_callback_depth();
    bool owned=false;
    for(const auto &b:state.seh_callbacks)
        if(b.cpu==c && b.depth==depth)owned=true;
    if(!owned)return;
    for(const auto &b:state.ssss_translator_callbacks)
        if(b.cpu==c)return; // no recursive translator for the same guest
    memory(context,0x2cc,"invalid translator CONTEXT");
    const uint32_t esp=c->r[R_ESP];
    const uint32_t low=rd32(c->fs_base+8),high=rd32(c->fs_base+4);
    if(esp<low || esp-low<32 || esp>high)fail("translator stack exhausted",esp);
    const uint32_t ptr=esp-8;
    memory(ptr,8,"invalid translator EXCEPTION_POINTERS");
    wr32(ptr,record);wr32(ptr+4,context);
    X86 saved=*c; // trivial storage; a translated throw may abandon this call.
    c->r[R_ESP]=ptr;
    const uint32_t args[]={rd32(record),ptr};
    state.ssss_translator_callbacks.push_back({c,depth+1});
    recomp_msvc_seh_enter(c);
    guest_call(c,callback,args,2);
    recomp_msvc_seh_leave(c);
    *c=saved; // translator returned; continue searching, preserve fault context.
}
'''+a)
    a='''    if (rd32(record) != 0xe06d7363 || rd32(record + 16) < 3) {
        set_eax(c, 1);
        return;
    }'''
    s=rep(s,a,'''    if (rd32(record) != 0xe06d7363 || rd32(record + 16) < 3) {
        if(rd32(record)!=0xe06d7363)ssss_translate_seh(c,record,arg(c,2),info);
        set_eax(c, 1);
        return;
    }''')
    a="void recomp_msvc_callback_leave(X86 *c, uint32_t depth) {"
    s=rep(s,a,a+'''
    for(size_t i=state.ssss_translator_callbacks.size();i-- > 0;)
        if(state.ssss_translator_callbacks[i].cpu==c &&
           state.ssss_translator_callbacks[i].depth>=depth)
            state.ssss_translator_callbacks.erase(state.ssss_translator_callbacks.begin()+i);''')
    a="void recomp_msvc_reset(X86 *c) {"
    s=rep(s,a,a+'''
    if(c)state.ssss_translators.erase(c);
    else state.ssss_translators.clear();
    for(size_t i=state.ssss_translator_callbacks.size();i-- > 0;)
        if(!c || state.ssss_translator_callbacks[i].cpu==c)
            state.ssss_translator_callbacks.erase(state.ssss_translator_callbacks.begin()+i);''')
    a='        {"msvcr100.dll","__clean_type_info_names_internal",ARGC_CDECL,ssss_type_cleanup},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","?_set_se_translator@@YAP6AXIPAU_EXCEPTION_POINTERS@@@ZP6AXI0@Z@Z",ARGC_CDECL,ssss_set_se_translator},''')
    p.write_text(s)
    p=k/"runtime/tests/msvc_eh_tests.cpp";s=p.read_text()
    a="static void nested(bool rethrow, bool fresh = false) {"
    s=rep(s,a,'''static const char *translator_name="?_set_se_translator@@YAP6AXIPAU_EXCEPTION_POINTERS@@@ZP6AXI0@Z@Z";
static uint32_t translator_calls=0,translator_unhandled=0;
static bool translator_throws=false;
static uint32_t translator_set(uint32_t target) {
    const uint32_t addr=imports_resolve("msvcr100.dll",translator_name);
    CHECK(addr && imports_argc(addr)==ARGC_CDECL);
    return guest_call(&cpu,addr,&target,1);
}
static void translator_callback(X86*c) {
    ++translator_calls;
    CHECK(arg(c,0)==0xe1234567u);
    const uint32_t ptr=arg(c,1);
    CHECK(gm_valid(ptr,8));
    const uint32_t record=rd32(ptr),context=rd32(ptr+4);
    CHECK(gm_valid(record,80)&&rd32(record)==arg(c,0));
    CHECK(gm_valid(context,0x2cc)&&rd32(context)==0x10003);
    if(translator_throws)raise(object,throw_info);
    set_eax(c,0);
}
static void translator_unhandled_hook(X86*,uint32_t record,uint32_t) {
    ++translator_unhandled;CHECK(rd32(record)==0xe1234567u);
}
static void ssss_translator_test() {
    reset();translator_calls=translator_unhandled=0;translator_throws=true;
    const uint32_t fn=imports_alloc_trampoline("tests.dll","translator",translator_callback,ARGC_CDECL);
    const uint32_t data=info(type),handler=stub(data);
    publish(outer_reg,0xffffffff,handler,1);
    CHECK(translator_set(fn)==0);
    CHECK(translator_set(0)==fn);
    CHECK(translator_set(fn)==0);
    jmp_buf *env=recomp_msvc_frame_enter(&cpu,handler,data);
    if(!setjmp(*env)) {
        cpu.r[R_ESP]-=4;wr32(cpu.r[R_ESP],continuation);
        recomp_seh_raise(&cpu,0xe1234567u,0,0,0);
        CHECK(false);std::abort();
    }
    CHECK(recomp_msvc_frame_land(&cpu)==continuation);
    CHECK(translator_calls==1&&catches==1&&destructions==1&&cleanups==1);
    CHECK(recomp_callback_depth()==0&&rd32(cpu.fs_base)==outer_reg);
    // The translated throw must retire the active translator boundary.
    // A returning translator continues search and is allowed to run again.
    translator_throws=false;
    recomp_seh_test_unhandled_hook(translator_unhandled_hook);
    wr32(outer_reg+8,1);
    CHECK(recomp_seh_raise(&cpu,0xe1234567u,0,0,0)==1);
    CHECK(translator_calls==2&&translator_unhandled==1);
    // /EHs skips translation; no bogus catch is manufactured.
    wr32(data+32,1);
    CHECK(recomp_seh_raise(&cpu,0xe1234567u,0,0,0)==1);
    CHECK(translator_calls==2&&translator_unhandled==2);
    recomp_seh_test_unhandled_hook(nullptr);
    wr32(cpu.fs_base,0xffffffff);recomp_msvc_frame_leave(&cpu);
    reset();cpu.r[R_ESP]=outer_reg-256;
    CHECK(translator_set(0)==0); // context reset clears the registration
}
'''+a)
    a="    crt_string_exception();"
    s=rep(s,a,a+"\n    ssss_translator_test();")
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    s=rep(s,a,'''    {
        const char*se="?_set_se_translator@@YAP6AXIPAU_EXCEPTION_POINTERS@@@ZP6AXI0@Z@Z";
        CHECK(invoke(c,crt,se,{0},ARGC_CDECL)==0);
        CHECK(invoke(c,crt,se,{0x12345678u},ARGC_CDECL)==0);
        CHECK(invoke(c,crt,se,{0x76543210u},ARGC_CDECL)==0x12345678u);
        CHECK(invoke(c,crt,se,{0},ARGC_CDECL)==0x76543210u);
        CHECK(invoke(c,crt,se,{0},ARGC_CDECL)==0);
    }
'''+a)
    p.write_text(s)
    # Regression floor: the new export must actually be in the real PE audit.
    p=ROOT/"ssss-names/validate.py";s=p.read_text()
    s=rep(s,'s.get("registered",0)<473','s.get("registered",0)<474')
    s=rep(s,'s.get("missing",0)>6','s.get("missing",0)>5')
    p.write_text(s)
    print("SSSS_SE_TRANSLATOR_APPLIED: guest callback, live SEH translation and reset tests",flush=True)

def main(k):
    dest=k/"runtime/ssss-demangle"
    shutil.copytree(H/"vendor",dest,dirs_exist_ok=False)
    p=k/"runtime/CMakeLists.txt";s=p.read_text()
    s=rep(s,"set(POP_RUNTIME_SOURCES\n","set(POP_RUNTIME_SOURCES\n  ssss-demangle/lib/Demangle/MicrosoftDemangle.cpp\n  ssss-demangle/lib/Demangle/MicrosoftDemangleNodes.cpp\n")
    for t in ("recomp_runtime","recomp_runtime_testing"):
        a="target_include_directories("+t+" PUBLIC \${POP_ROOT} \${CMAKE_CURRENT_SOURCE_DIR})".replace("\\$","$")
        s=rep(s,a,a+"\ntarget_include_directories("+t+" PRIVATE \${CMAKE_CURRENT_SOURCE_DIR}/ssss-demangle/include)".replace("\\$","$"))
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    s=rep(s,"#include <vector>","#include <vector>\n#include <map>\n#include <mutex>\n#include <string>\n#include \"llvm/Demangle/Demangle.h\"")
    a="void typeinfo_destruct(X86 *c) {"
    s=rep(s,a,(H/"cache.inc").read_text()+"\n"+a+"\n    ssss_type_forget(c->r[R_ECX]);")
    a='        {"msvcr80.dll", "??1type_info@@UAE@XZ", 0, typeinfo_destruct},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","?_name_internal_method@type_info@@QBEPBDPAU__type_info_node@@@Z",1,ssss_type_name},
        {"msvcr100.dll","__clean_type_info_names_internal",ARGC_CDECL,ssss_type_cleanup},''')
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";s=p.read_text()
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"abi.inc").read_text()+"\n"+a))
    prepare_translator(k)
    print("SSSS_NAMES_APPLIED: pinned Microsoft demangler, cached guest type names and scoped cleanup",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
