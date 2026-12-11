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
    def test_native_resolution_and_upscaler(self):
        cfg={"game":"01004BC0166CC000","settings":[{"env":"DM_PRESENT_UPSCALE","default":"metalfx"}]}
        rows={r["env"]:r for r in configure_launcher(cfg)["settings"]}
        res=rows["DM_FFVII_RENDER_PERCENT"]
        self.assertEqual(res["default"],"original")
        self.assertEqual([x[0] for x in res["options"]],["original","auto","66.666664","75","85","100","112.5","125","150"])
        self.assertEqual(rows["DM_PRESENT_UPSCALE"]["default"],"off")
        self.assertEqual([x[0] for x in rows["DM_PRESENT_UPSCALE"]["options"]],["off","metalfx","metalfx4k","metalfxauto"])
    def test_framegen_opt_in(self):
        rows={r["env"]:r for r in configure_launcher({"game":"01004BC0166CC000","settings":[]})["settings"]}
        self.assertEqual(rows["DM_FRAMEGEN"]["default"],"0")
        self.assertEqual([x[0] for x in rows["DM_FRAMEGEN"]["options"]],["0","1"])
        self.assertEqual(rows["DM_FFVII_FG_SEARCH"]["default"],"fast")
        self.assertEqual([x[0] for x in rows["DM_FFVII_FG_SEARCH"]["options"]],["fast","full"])
    def test_backend_experiments_are_opt_in(self):
        rows={r["env"]:r for r in configure_launcher({"game":"01004BC0166CC000","settings":[]})["settings"]}
        self.assertEqual(rows["DM_NVN_BARRIER"]["default"],"full")
        self.assertEqual(rows["DM_PRESENT_DRAIN"]["default"],"0")
        self.assertEqual([x[0] for x in rows["DM_NVN_BARRIER"]["options"]],["full","game"])
        self.assertEqual([x[0] for x in rows["DM_PRESENT_DRAIN"]["options"]],["0","1"])
    def test_wrong_game(self):
        for wrong in ("other", "0100453019AA8000"):
            with self.subTest(game=wrong), self.assertRaises(ValueError):
                configure_launcher({"game":wrong,"settings":[]})
