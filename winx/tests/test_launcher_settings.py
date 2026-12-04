import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from launcher_settings import configure_launcher
from runtime_tuning import EDITS, patch_text
class TestLauncher(unittest.TestCase):
    def test_defaults_and_unique_rows(self):
        d=configure_launcher({"game":"010052002750A000","settings":[{"env":"DM_PSO_PREBUILD","default":"1"},{"env":"DM_FPS_TARGET","default":"60"}]})
        rows={r["env"]:r for r in d["settings"]}
        self.assertEqual(len(rows),len(d["settings"]))
        self.assertEqual(rows["DM_FPS_TARGET"]["options"],[["30","30 FPS"],["60","60 FPS"]])
        self.assertEqual(rows["DM_PRESENT_INTERVAL"]["default"],"display")
        self.assertEqual(rows["DM_PSO_PREBUILD"]["default"],"0")
        self.assertEqual(rows["DM_PSO_PREPARE_THREADS"]["default"],"2")
    def test_wrong_game(self):
        with self.assertRaises(ValueError): configure_launcher({"game":"other","settings":[]})
    def test_patch_anchors(self):
        src="\n".join(old for old,new in EDITS)
        patched=patch_text(src)
        for old,new in EDITS:
            self.assertIn(new,patched)
        with self.assertRaises(RuntimeError): patch_text("")
