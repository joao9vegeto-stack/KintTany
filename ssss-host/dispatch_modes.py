#!/usr/bin/env python3
"""Select the native dispatcher from either approved generator form.

The Linux audit-only weak callback hook must never be used by the native
host. Validate the actual emitted C source as well as the Python generator.
"""
import argparse
import ast
import pathlib

ORIGINAL = 'void recomp_call(X86 *c, uint32_t target) { stub_trap(c, "call", target); }'
AUDIT = '''#if !defined(__APPLE__) && !defined(_WIN32)
extern int ssss_audit_callback_dispatch(X86 *, uint32_t) __attribute__((weak));
#endif
void recomp_call(X86 *c, uint32_t target) {
#if !defined(__APPLE__) && !defined(_WIN32)
    if (ssss_audit_callback_dispatch && ssss_audit_callback_dispatch(c, target)) return;
#endif
    stub_trap(c, "call", target);
}'''
JUMP = 'void recomp_jump(X86 *c, uint32_t target) { stub_trap(c, "jump", target); }'
NATIVE = '''void ssss_bridge_enter(X86*,uint32_t);
void recomp_call(X86 *c, uint32_t target) { ssss_bridge_enter(c,target); }'''
NATIVE_JUMP = 'void recomp_jump(X86 *c, uint32_t target) { ssss_bridge_enter(c,target); }'

def table(source):
    tree=ast.parse(source)
    values=[node.value for node in tree.body if isinstance(node,ast.Assign)
            and any(isinstance(t,ast.Name) and t.id=="TABLE_C" for t in node.targets)]
    if len(values)!=1:raise RuntimeError("Expected one generator TABLE_C")
    result=ast.literal_eval(values[0])
    if not isinstance(result,str):raise RuntimeError("Invalid generator TABLE_C")
    return result

def select_native(source):
    old=table(source)
    if old.count(AUDIT)==1 and ORIGINAL not in old:
        call=AUDIT
    elif old.count(ORIGINAL)==1 and "ssss_audit_callback_dispatch" not in old:
        call=ORIGINAL
    else:
        raise RuntimeError("Unknown or duplicate callback dispatch form")
    if source.count(call)!=1 or source.count(JUMP)!=1 or old.count(JUMP)!=1:
        raise RuntimeError("Invalid native dispatch seam")
    result=source.replace(call,NATIVE,1).replace(JUMP,NATIVE_JUMP,1)
    emitted=table(result)
    expected=old.replace(call,NATIVE,1).replace(JUMP,NATIVE_JUMP,1)
    if emitted!=expected or "ssss_audit_callback_dispatch" in emitted:
        raise RuntimeError("Native generator retained audit-only dispatch")
    if emitted.count("ssss_bridge_enter(c,target);")!=2:
        raise RuntimeError("Native call/jump bridge mismatch")
    return result

def verify_prepared(kit):
    path=kit/"tools/gen_stub_translation.py"
    source=path.read_text()
    before=table(source)
    if before.count(AUDIT)!=1:
        raise RuntimeError("Prepared generator lacks approved Linux audit hook")
    after=select_native(source)
    original=source.replace(AUDIT,ORIGINAL,1)
    if table(select_native(original))!=table(after):
        raise RuntimeError("Native dispatch depends on input generator variant")
    for bad in (source.replace(JUMP,"",1),source.replace(AUDIT,AUDIT+AUDIT,1),
                after,source.replace(AUDIT,AUDIT.replace("stub_trap","unexpected_trap"),1)):
        try:select_native(bad)
        except RuntimeError:continue
        raise RuntimeError("Invalid dispatch variant accepted")
    if path.read_text()!=source:raise RuntimeError("Regression test mutated generator")
    print("SSSS_NATIVE_DISPATCH_PREFLIGHT_OK: prepared and original forms agree; four invalid variants rejected; audit generator unchanged",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--kit",type=pathlib.Path,required=True)
    verify_prepared(p.parse_args().kit)
