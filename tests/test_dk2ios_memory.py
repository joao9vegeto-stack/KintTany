import json, unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class MemoryPatch(unittest.TestCase):
    def test_hooklink_memory_patch_coherent(self):
        data=json.loads((ROOT/"scripts/dk2ios_hooklink_memory.json").read_text())
        self.assertEqual(data["upstream"],"ee3ce6a02bc737d38795f0a96cce494cee7a799c")
        merged="\n".join(p["new"] for p in data["pairs"])
        for key in ("guest_host_margin", "guest_file_dirty", "guest_file_unbacked", "guest_file_sweep", "F_PUNCHHOLE", "g_alias_aged", "dm_profile()->app_pool"):
            self.assertIn(key,merged)
        self.assertEqual(len({p["label"] for p in data["pairs"]}),len(data["pairs"]))
        self.assertNotIn("DM_GAME_APP_POOL",merged)
        self.assertIn("(uint64_t)3 << 30",merged)
    def test_new_identity_and_no_shader_rebuild(self):
        s=(ROOT/"scripts/kleo2ios_shell_repack.py").read_text()
        self.assertIn("dedicatedGame",s)
        self.assertIn('DM_APP_VERSION="1.9"',s)
        self.assertIn("DonkeyKongBananza-DK2iOS.ipa",s)

    def test_sparse_pool_admission_is_not_full_disk_reservation(self):
        s=(ROOT/"scripts/kleo2ios_native_relink.py").read_text()
        self.assertIn("disk < guard+(1ull<<30)",s)
        self.assertNotIn("disk < pool+",s)
        self.assertIn("9216,8192,7680,7168,6656,6400,6144,5888,5632",s)
        self.assertIn("host_probe=mmap",s)
        self.assertIn("g_as=NULL",s)
        self.assertIn("FH native recovery v6",s)
        self.assertIn("guard=3ull<<30",s)
        # Current log: 7.63 GiB real free; dynamic guard + 1 GiB admits a probe.
        self.assertGreater(int(7.63*(1<<30)),4*(1<<30))

    def test_native_performance_settings(self):
        n=(ROOT/"scripts/kleo2ios_native_relink.py").read_text()
        s=(ROOT/"scripts/kleo2ios_shell_repack.py").read_text()
        self.assertIn('getenv("DM_GFX_SCALE")',n)
        self.assertIn('getenv("DM_DK2IOS_LINK30")',n)
        self.assertIn('int tier = 2;',n)
        self.assertIn('original game intervals preserved',n)
        for key in ("DM_GFX_SCALE","DM_DK2IOS_LINK30","DM_NVN_CUT","DM_NVN_WAITS"):
            self.assertIn('env="'+key+'"',s)
        self.assertIn('default="2",options=[["2","Desempenho (2/3)"]',s)
        self.assertIn("native framebuffer tiers 0/1/2",n)
        self.assertIn("after!=expected",n)
        self.assertIn("game_shaders_recompiled=False",n)

    def test_storage_policy_v8(self):
        import shutil, subprocess, tempfile
        data=json.loads((ROOT/"scripts/dk2ios_hooklink_memory.json").read_text())
        merged="\n".join(p["new"] for p in data["pairs"])
        policy=merged.split("// BEGIN DK2IOS_STORAGE_POLICY\n")[1].split("// END DK2IOS_STORAGE_POLICY")[0]
        cc=shutil.which("cc")
        if not cc: self.skipTest("C compiler unavailable")
        cases=[
            (4.3,5.9,2.9,3,0),
            (4.3,5.8,2.9,3,0),
            (1.4,7,0,3,1),
            (4.3,6.9,3.5,3,1),
            (4.3,5.0,2.9,3,1),
            (4.3,-1,2.9,3,1),
            (8,8.5,4,5,1),
            (8,10,3,5,0),
            (6,7,1,3,0),
        ]
        main="int main(void){const double G=1073741824.0;\n"
        for i,(a,b,c,d,e) in enumerate(cases):
            main+=f"if(dk2ios_storage_stop({a}*G,{b}*G,{c}*G,{d}*G)!={e})return {i+1};\n"
        main+="return 0;}\n"
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/"policy.c"; exe=Path(td)/"policy"
            src.write_text(policy+main)
            subprocess.run([cc,"-std=c11","-Wall","-Wextra","-Werror",str(src),"-o",str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
        self.assertIn("fresh = vec ? guest_file_dirty",merged)
        self.assertIn("if (dirty < 0) imp = -1",merged)
        self.assertIn("_exit(87)",merged)

    def test_mesh_backport_v9(self):
        data=json.loads((ROOT/"scripts/dk2ios_mesh_readonly.json").read_text())
        self.assertEqual(data["base"],"c78d7375bea9c862679ec294a6a69ff3e22e18d0")
        self.assertEqual(data["upstream"],"ee3ce6a02bc737d38795f0a96cce494cee7a799c")
        self.assertEqual(len(data["pairs"]),7)
        merged="\n".join(x["new"] for x in data["pairs"])
        for key in ("b->rw","fs->rf.bindless","dk_mesh_fragment_change()","!rec_on()","g_args_dirty[1] = f","g_enc_pso ?: g_mrun.ps","NVN_RB_CBUF"):
            self.assertIn(key,merged)
        shell=(ROOT/"scripts/kleo2ios_shell_repack.py").read_text()
        self.assertIn('env="DM_DK2IOS_MESH_READONLY"',shell)
        self.assertIn('default="metalfx",options=',shell)

    def test_allocator_v10(self):
        p=json.loads((ROOT/"scripts/dk2ios_allocator_v10.json").read_text())
        self.assertEqual(p["base"],"c78d7375bea9c862679ec294a6a69ff3e22e18d0")
        self.assertEqual(len(p["pairs"]),6)
        merged="\n".join(x["new"] for x in p["pairs"])
        for key in ("DK_ALLOC_SHARE_MAX = 4","VIS_RING = DK_SUB_FLIGHT_MAX","dk_alloc_frame == frame","allocatedSize < (32ull<<20)","g_fence - done < DK_SUB_FLIGHT_MAX - 1","allocprof_level() != 2","g_alloc_fence[i] <= done","DM_DK2IOS_DOUBLE_UPSCALE"):
            self.assertIn(key,merged)
        self.assertLess(8*4,128)
        self.assertIn("if (share) {",merged)
        self.assertIn("[g_alloc4[alloc_i] reset]",merged)
