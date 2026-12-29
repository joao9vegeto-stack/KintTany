#!/usr/bin/env python3
"""Consolidated Win32 resource/drag and VC10 bad_cast object support."""
import argparse,pathlib
H=pathlib.Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Win32/RTTI seam: "+a[:120])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/misc.cpp";s=p.read_text()
    a="const ImportShim g_misc_shims[] = {"
    s=rep(s,a,(H/"win32-drop.inc").read_text()+"\n"+a+'''
    {"shell32.dll","DragQueryPoint",2,ssss_drag_point},
    {"shell32.dll","DragFinish",1,ssss_drag_finish},
    {"shell32.dll","DragQueryFileW",4,ssss_drag_file<true>},
    {"shell32.dll","DragQueryFileA",4,ssss_drag_file<false>},''')
    p.write_text(s)
    p=k/"runtime/user32_wide.cpp";s=p.read_text()
    a="void draw_text(X86 *c) {"
    s=rep(s,a,(H/"win32-image.inc").read_text()+"\n"+a)
    a='    W("LoadBitmapW", 2, load_bitmap),'
    s=rep(s,a,a+'\n    W("LoadImageW", 6, ssss_load_image_w),')
    p.write_text(s)
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    a="const ImportShim g_kernel32_shims[] = {"
    s=rep(s,a,(H/"win32-thread.inc").read_text()+"\n"+a+'\n    {"kernel32.dll","SetThreadIdealProcessor",2,ssss_ideal_processor},')
    p.write_text(s)
    p=k/"runtime/msvc_eh.cpp";s=p.read_text()
    a="void typeinfo_vtable(uint32_t table) {"
    s=rep(s,a,(H/"badcast.inc").read_text()+"\n"+a)
    a='        {"msvcr80.dll", "??1type_info@@UAE@XZ", 0, typeinfo_destruct},'
    s=rep(s,a,a+'''
        {"msvcr100.dll","??0bad_cast@std@@QAE@PBD@Z",1,ssss_badcast_message},
        {"msvcr100.dll","??0bad_cast@std@@QAE@ABV01@@Z",1,ssss_badcast_copy},
        {"msvcr100.dll","??1bad_cast@std@@UAE@XZ",0,ssss_badcast_dtor},''')
    a='    imports_register_data_init("msvcr80.dll", "??_7type_info@@6B@", 4, typeinfo_vtable, 4);'
    s=rep(s,a,a+'\n    imports_register_data_init("msvcr100.dll","??_7bad_cast@std@@6B@",8,ssss_badcast_vtable,4);')
    p.write_text(s)
    p=H/"audit.cpp";s=p.read_text()
    s=rep(s,'#include "runtime/memory.h"','#include "runtime/memory.h"\n#include "runtime/resources.h"\n#include "runtime/gdi_image.h"')
    a='    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(s,a,(H/"win32-rtti-abi.inc").read_text()+"\n"+a))
    print("SSSS_WIN32_RTTI_APPLIED: four DROPFILES exports, image resource subset, virtual processor hint, three bad_cast object exports",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
