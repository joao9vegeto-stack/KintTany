"""Compile the exact portable UHD geometry gate embedded in the Metal patch."""
import pathlib, subprocess, tempfile, unittest
class UHDTests(unittest.TestCase):
    def test_uhd_geometry(self):
        p=pathlib.Path(__file__).resolve().parents[2]/"patches/0079-ffvii-metalfx-spatial-uhd-presentation.patch"
        code=p.read_text().split("+// FFVII_UHD_POLICY_BEGIN\n",1)[1].split("+// FFVII_UHD_POLICY_END",1)[0]
        code="\n".join(line[1:] for line in code.splitlines())
        harness=r'''
#include <assert.h>
int main(void) {
    assert(ffvii_uhd_eligible(1280,720,2144,1206));
    assert(ffvii_uhd_eligible(1920,1080,2144,1206));
    assert(ffvii_uhd_eligible(856,480,2144,1206));
    assert(!ffvii_uhd_eligible(1920,1080,2622,1206));
    assert(!ffvii_uhd_eligible(1440,1080,1608,1206));
    assert(!ffvii_uhd_eligible(0,0,2144,1206));
    assert(!ffvii_uhd_eligible(3840,2160,2144,1206));
    assert(!ffvii_uhd_eligible(4096,2160,2144,1206));
    assert(!ffvii_uhd_eligible(1280,720,0,0));
    assert(!ffvii_uhd_eligible(1280,720,5120,2880));
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as d:
            src=pathlib.Path(d)/"uhd.c"; exe=src.with_suffix("")
            src.write_text(code+"\n"+harness)
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(src),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
if __name__=="__main__": unittest.main()
