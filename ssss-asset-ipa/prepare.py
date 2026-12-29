"""Fix signed low DWORD expansion, observe actual successful CPK reads."""
from pathlib import Path
import argparse
H=Path(__file__).resolve().parent
ROOT=H.parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("asset IPA seam changed: "+a[:120])
    return s.replace(a,b,1)
def kernel(k):
    p=k/"runtime/kernel32.cpp";s=p.read_text()
    s=rep(s,'''    int64_t off = dist;
    if (phigh)
        off |= ((int64_t)(int32_t)rd32(phigh)) << 32;''','''    // The low DWORD is unsigned when the high DWORD is supplied.
    // Signed multiplication is defined even for INT32_MIN.
    if (method > 2 || (phigh && (phigh < 0x10000u || !gm_valid(phigh, 4)))) {
        set_last_error(87u); // ERROR_INVALID_PARAMETER
        set_eax(c, INVALID_HANDLE_VALUE_);
        return;
    }
    int64_t off = dist;
    if (phigh)
        off = int64_t(int32_t(rd32(phigh))) * INT64_C(4294967296) + uint32_t(dist);''')
    s=rep(s,'''    if (phigh)
        wr32(phigh, (uint32_t)((uint64_t)pos >> 32));
    set_eax(c, (uint32_t)pos);''','''    if (phigh)
        wr32(phigh, (uint32_t)((uint64_t)pos >> 32));
    set_last_error(ERROR_SUCCESS_);
    set_eax(c, (uint32_t)pos);''')
    s=rep(s,'''    int64_t n = file_read(o, g_mem + buf, want);
    if (recomp_env("TRACE_FILES"))''','''    // Capture the basename before file_read may yield to another guest thread.
    const auto &path=o->path;
    const char *asset=nullptr;
    if(path.size()>=12&&path.compare(path.size()-12,12,"resource.cpk")==0)asset="resource.cpk";
    if(path.size()>=12&&path.compare(path.size()-12,12,"localize.cpk")==0)asset="localize.cpk";
    int64_t n = file_read(o, g_mem + buf, want);
    if(asset&&n>0){
        static std::atomic<unsigned> samples[2]{};
        const unsigned which=asset[0]=='r'?0u:1u;
        if(samples[which].fetch_add(1,std::memory_order_relaxed)<8u){
            fprintf(stderr,"SSSS_CPK_READ %s bytes=%lld\\n",asset,(long long)n);
            fflush(stderr);
        }
    }
    if (recomp_env("TRACE_FILES"))''')
    p.write_text(s)
    p=ROOT/"ssss-host/audit.cpp";a='    CHECK(!imports_resolve("steam_api.dll","__SSSS_UNKNOWN_TEST_EXPORT"));'
    p.write_text(rep(p.read_text(),a,(H/"file-test.inc").read_text()+a))
    print("SSSS_LARGE_FILE_FIX_APPLIED",flush=True)
def package():
    p=ROOT/"ssss-host/package.py";s=p.read_text()
    s=rep(s,'DEST="1ekVtvSEDpqMe9cPncm7-TcdGo1CTZ_AT"','DEST="1qM8iM2Rz3mb_CZ9QhCrWWouBepxdhFVA"')
    s=rep(s,'SSSS2iOS-graphics-test-{','SSSS2iOS-real-assets-test-{')
    s=rep(s,'SSSS2iOS-graphics-test.pending','SSSS2iOS-real-assets-test.pending')
    s=rep(s,'    native=json.loads((O/"native-host.json").read_text())','''    gate=json.loads((O/"device-test-gate.json").read_text())
    if gate.get("private_test_allowed") is not True or gate.get("gameplay_verified") is not False:
        raise RuntimeError("Experimental IPA gate not met")
    native=json.loads((O/"native-host.json").read_text())''')
    p.write_text(s);compile(s,str(p),"exec")
    print("SSSS_PRIVATE_TEST_DESTINATION_READY",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--kit",type=Path);p.add_argument("--package",action="store_true");a=p.parse_args()
    if a.package:package()
    elif a.kit:kernel(a.kit)
    else:p.error("Specify --kit or --package")
