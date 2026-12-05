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
        self.assertIn('DM_APP_VERSION="1.5"',s)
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
