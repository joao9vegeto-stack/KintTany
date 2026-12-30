"""Read back the actual XInput state delivered to the original game.
Diagnostic receipt is opt-in (dedicated test); no change to production pad mapping."""
from pathlib import Path
import shutil
H=Path(__file__).resolve().parent
def rep(s,a,b):
    if s.count(a)!=1:raise RuntimeError("Navigation seam changed: "+a[:150])
    return s.replace(a,b,1)
def apply(k):
    shutil.copyfile(H/"navigation-replay.h",k/"host/ssss_navigation_replay.h")
    p=k/"dx/xinput.cpp";s=p.read_text()
    s=rep(s,"#include <vector>","#include <vector>\n#include <atomic>\n#include <cstdlib>\n#include <cstdio>")
    a="void XInputGetState_(X86 *c) {"
    s=rep(s,a,r'''static std::atomic<uint64_t> ssss_input_receipt{0};
static bool ssss_input_probe_enabled(){
    static const bool enabled=[](){const char*e=std::getenv("RECOMP_SSSS_FIRST_FRAME");return e&&*e=='1';}();
    return enabled;
}
'''+a)
    a='''    else
        gm_zero(out + STATE_OFF_Gamepad, GP_SIZE);
    set_eax(c, XI_ERROR_SUCCESS);'''
    s=rep(s,a,r'''    else
        gm_zero(out + STATE_OFF_Gamepad, GP_SIZE);
    if(ssss_input_probe_enabled()){
        const uint16_t buttons=rd16(out+STATE_OFF_Gamepad+GP_OFF_wButtons);
        const uint64_t wire=(uint64_t(packet)<<16)|buttons;
        const uint64_t prev=ssss_input_receipt.exchange(wire,std::memory_order_release);
        static bool first=true;
        if(first||prev!=wire){
            first=false;fprintf(stderr,"SSSS_XINPUT_GUEST_STATE packet=%u buttons=%04x enabled=%d\n",packet,unsigned(buttons),int(g_enabled));
        }
    }
    set_eax(c, XI_ERROR_SUCCESS);''')
    a="void xinput_register() {"
    s=rep(s,a,'''extern "C" uint64_t ssss_xinput_probe_receipt(void){
    return ssss_input_receipt.load(std::memory_order_acquire);
}
'''+a)
    p.write_text(s)
    print("SSSS_NAVIGATION_RECEIPT_CONTRACT_READY",flush=True)
