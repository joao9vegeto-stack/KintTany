import unittest
from verify import reasons
class Gate(unittest.TestCase):
    def test_actual_failed_build(self):
        r={"crt_reached":True,"authorized_platform_provider":False,"gameplay_verified":False,
           "next_blocked_import":"steam_api.dll!SteamUtils","exit_code":42}
        a={"rounds":[{"seed":"0043c4e0","compiled":1}]}
        f=reasons(r,a)
        self.assertIn("blocked import: steam_api.dll!SteamUtils",f)
        self.assertIn("authorized platform provider unavailable",f)
        self.assertIn("gameplay not verified",f)
        self.assertIn("nonzero or missing exit code",f)
    def test_missing_report_fields(self):self.assertTrue(reasons({},{}))
    def test_complete_report(self):
        r={"crt_reached":True,"authorized_platform_provider":True,"gameplay_verified":True,"exit_code":0}
        a={"rounds":[{"seed":"0043c4e0","compiled":1}]}
        self.assertEqual(reasons(r,a),[])
    def test_timeout_or_missing_target(self):
        self.assertIn("execution timeout",reasons({"timed_out":True},{}))
        self.assertIn("unresolved native target",reasons({"unresolved_native_target_observed":True},{}))
if __name__=="__main__":unittest.main(verbosity=2)
