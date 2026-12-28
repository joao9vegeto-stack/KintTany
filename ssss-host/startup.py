#!/usr/bin/env python3
"""Patch exact startup APIs identified by device trace; no DRM changes."""
import argparse,pathlib
HERE=pathlib.Path(__file__).resolve().parent
def replace(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Pinned startup seam changed: "+a[:100])
    return s.replace(a,b,1)
def main(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    # Add definitions after the existing kernel implementations, before table.
    anchor="const ImportShim g_kernel32_shims[] = {"
    entries=[
        ("HeapSetInformation",4,"ssss_heap_set_information"),
        ("EncodePointer",1,"ssss_encode_pointer"),("DecodePointer",1,"ssss_decode_pointer"),
        ("IsProcessorFeaturePresent",1,"ssss_processor_feature"),
        ("InitializeCriticalSectionAndSpinCount",2,"ssss_init_critical_spin"),
        ("SetCurrentDirectoryW",1,"ssss_set_current_directory_w"),
        ("GetFileSizeEx",2,"ssss_get_file_size_ex"),("CreateSemaphoreW",4,"ssss_create_semaphore_w"),
        ("LocalFileTimeToFileTime",2,"ssss_local_filetime")]
    defs=(HERE/"startup-kernel.inc").read_text()
    # Policy on allocator metadata: check the invariant after a rejected
    # free/reallocation if process requested termination. Invalid input alone
    # returns failure; a damaged allocator invariant terminates.
    policy='''static bool ssss_heap_terminate_on_corruption=false;
static uint64_t ssss_heap_policy_generation=0;'''
    defs=replace(defs,policy,"")
    s=replace(s,"void k_HeapCreate(X86 *c) {",policy+'''
static void ssss_heap_check_on_failure(){
    if(ssss_heap_terminate_on_corruption&&ssss_heap_policy_generation==mem_generation()){
        const auto error=heap_check();
        if(!error.empty()){fprintf(stderr,"[heap] corruption: %s\\n",error.c_str());abort();}
    }
}
void k_HeapCreate(X86 *c) {''')
    s=replace(s,"    set_eax(c, heap_free(arg(c, 2)) ? 1 : 0);",'''    bool ok=heap_free(arg(c,2));
    if(!ok)ssss_heap_check_on_failure();
    set_eax(c,ok?1:0);''')
    s=replace(s,"    set_eax(c, heap_realloc(ptr, size, (flags & 8) != 0));",'''    uint32_t result=heap_realloc(ptr,size,(flags&8)!=0);
    if(!result)ssss_heap_check_on_failure();
    set_eax(c,result);''')
    s=replace(s,anchor,defs+"\n"+anchor+"\n"+''.join(f'    {{"KERNEL32.dll", "{n}", {a}, {f}}},\n' for n,a,f in entries))
    p.write_text(s)
    p=k/"host/boot.cpp";s=p.read_text()
    s=replace(s,'    const bool mods_enabled = g_opt.load_mods && !recomp_env("NO_MODS");','''    // SSSS has no verified kit mod symbol map. Disable only the unrelated
    // optional mod system, retaining the writable profile/saves below.
    const bool mods_enabled = false;
    fprintf(stderr,"[boot] SSSS2iOS: inherited mods disabled; native guest startup\\n");''')
    p.write_text(s)
    p=HERE/"audit.cpp";s=p.read_text()
    s=replace(s,'    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));',(HERE/"startup-abi.inc").read_text()+'\n    CHECK(!imports_resolve("msvcr100.dll","__SSSS_UNKNOWN_TEST_EXPORT"));')
    p.write_text(s)
    print("SSSS_STARTUP_PATCH_APPLIED: 9 kernel imports; optional legacy mods disabled",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=pathlib.Path,required=True);main(p.parse_args().kit)
