"""Compile the exact portable controller extracted from the runtime patch."""
import pathlib, subprocess, tempfile, unittest
class AdaptiveTests(unittest.TestCase):
    def test_policy(self):
        root=pathlib.Path(__file__).resolve().parents[2]
        patch=(root/"patches/0078-ffvii-build-guarded-native-render-percentage.patch").read_text()
        code=patch.split("+// FFVII_ADAPTIVE_POLICY_BEGIN\n",1)[1].split("+// FFVII_ADAPTIVE_POLICY_END",1)[0]
        code="\n".join(line[1:] for line in code.splitlines())
        harness=r'''
#include <assert.h>
static void samples(ffvii_quality_t *q, double ms, int n) {
    while (n--) ffvii_quality_sample(q, ms, 13.0);
}
int main(void) {
    assert(ffvii_game_budget(8.0, 1000.0/60.0, 4.46, 5.61, 1) == 2.0);
    assert(ffvii_game_budget(8.0, 1000.0/60.0, 2.0, 2.0, 1) == 8.0);
    assert(ffvii_game_budget(13.0, 1000.0/60.0, 3.0, 0.0, 0) > 12.6);
    ffvii_quality_t q={.index=10};
    samples(&q,25,30); assert(q.index==8);
    samples(&q,25,45); assert(q.index==8);
    samples(&q,25,30); assert(q.index==6);
    samples(&q,25,75); assert(q.index==4);
    samples(&q,25,75); assert(q.index==2);
    samples(&q,25,75); assert(q.index==0);
    samples(&q,25,75); assert(q.index==0);
    samples(&q,8,450); assert(q.index==0);
    samples(&q,8,30); assert(q.index==1);
    samples(&q,8,45); assert(q.index==1);
    samples(&q,8,29); samples(&q,200,1); assert(q.index==1);
    samples(&q,12,60); assert(q.index==1);
    samples(&q,14,30); assert(q.index==1);
    samples(&q,14,30); assert(q.index==0);
    samples(&q,-1,200); assert(q.index==0);
    ffvii_quality_t capped={.index=5,.ceiling=5};
    samples(&capped,2,2000); assert(capped.index==5);
    samples(&capped,25,300); assert(capped.index==0);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as temp:
            src=pathlib.Path(temp)/"policy.c"; exe=src.with_suffix("")
            src.write_text(code+"\n"+harness)
            subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(src),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
if __name__=="__main__": unittest.main()
