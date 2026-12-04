import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from launcher_settings import configure_launcher
class TestLauncher(unittest.TestCase):
    def test_fps(self):
        d=configure_launcher({"game":"010052002750A000","settings":[]})
        rows=[r for r in d["settings"] if r["env"]=="DM_FPS_TARGET"]
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["options"],[["30","30 FPS"],["60","60 FPS"]])
    def test_wrong_game(self):
        with self.assertRaises(ValueError): configure_launcher({"game":"other","settings":[]})
