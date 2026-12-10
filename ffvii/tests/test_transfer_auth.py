"""Offline tests for token normalization and artifact authorization."""
import importlib.util, pathlib, sys, types, unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
# Avoid importing Colab and Drive from this unit test.
spec=importlib.util.spec_from_file_location("ffvii_transfer_test",ROOT/"colab/transfer_ipa.py")
mod=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{"run_colab":types.SimpleNamespace(drive_api=None,list_children=None,create_folder=None)}):
    spec.loader.exec_module(mod)
class AuthTests(unittest.TestCase):
    def test_normalization(self):
        for text in (" abc ", "'abc'", "Bearer abc", "Authorization: token abc"):
            self.assertEqual(mod.normalize_token(text),"abc")
        self.assertEqual(mod.normalize_token("abc def"),"")
    def test_retry_rejected_token(self):
        bad=types.SimpleNamespace(status_code=401,headers={})
        good=types.SimpleNamespace(status_code=302,headers={"Location":"https://example.invalid/archive"})
        with patch.object(mod.requests,"get",side_effect=[bad,good]) as get:
            url,token=mod.artifact_redirect(123,"old",login=lambda: "new")
            self.assertEqual(token,"new")
            self.assertEqual(url,"https://example.invalid/archive")
            self.assertEqual([c.kwargs["auth"].token for c in get.call_args_list],["old","new"])
    def test_no_pat_starts_oauth(self):
        good=types.SimpleNamespace(status_code=302,headers={"Location":"https://example.invalid/archive"})
        with patch.object(mod.requests,"get",return_value=good):
            url,token=mod.artifact_redirect(123,None,login=lambda: "oauth")
            self.assertEqual(token,"oauth")
            self.assertEqual(url,"https://example.invalid/archive")
    def test_public_auth_does_not_leak_token(self):
        req=mod.requests.Request("GET","https://api.github.com",headers={"Authorization":"Bearer old"},auth=mod.ExplicitAuth()).prepare()
        self.assertNotIn("Authorization",req.headers)
if __name__=="__main__": unittest.main()
