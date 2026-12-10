import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from launcher_settings import configure_launcher
class TestLauncher(unittest.TestCase):
    def test_defaults_and_unique_rows(self):
        d=configure_launcher({"game":"01004BC0166CC000","settings":[{"env":"DM_PSO_PREBUILD","default":"1"},{"env":"DM_FPS_TARGET","default":"60"}]})
        rows={r["env"]:r for r in d["settings"]}
        self.assertEqual(len(rows),len(d["settings"]))
        self.assertEqual(rows["DM_FPS_TARGET"]["options"],[["30","30 FPS"],["60","60 FPS"]])
    def test_hybrid_requires_pulling_validation(self):
        for ready in (True, False):
            d=configure_launcher({"game":"01004BC0166CC000","settings":[{"env":"DM_PSO_MTL4","default":"0"}]},metal4_ready=ready)
            rows={r["env"]:r for r in d["settings"]}
            self.assertEqual(rows["DM_PSO_MTL4"]["default"],"1" if ready else "0")
            self.assertEqual(rows["DM_PSO_PREPARE"]["default"],"1")
            self.assertEqual(len(rows),len(d["settings"]))
    def test_wrong_game(self):
        for wrong in ("other", "0100453019AA8000"):
            with self.subTest(game=wrong), self.assertRaises(ValueError):
                configure_launcher({"game":wrong,"settings":[]})
