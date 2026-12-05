import io, json, plistlib, sys, unittest, zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from kleo2ios_shell_repack import inspect_source, TITLE, CHAIN, FW

class RecoveryTests(unittest.TestCase):
    def archive(self, chain=CHAIN, shader=True):
        data=io.BytesIO()
        root="Payload/Recovered_UUID.app"
        p=root+"/"+FW+"/"
        m=dict(title_id=TITLE,chain=chain,package_version="v458752",
               framework=FW.split("/")[-1],framework_executable="Game",
               profile="profile.tsv",launcher="launcher.json",shader_map="shader_map.tsv")
        with zipfile.ZipFile(data,"w") as z:
            z.writestr(root+"/Info.plist",plistlib.dumps(dict(CFBundleExecutable="patched")))
            z.writestr(p+"game.manifest.json",json.dumps(m))
            z.writestr(p+"Game",b"fake")
            z.writestr(p+"profile.tsv","mem_reserve\t0x180000000")
            z.writestr(p+"launcher.json","{}")
            z.writestr(p+"shader_map.tsv","line\n"*23638)
            if shader: z.writestr(p+"msl/"+CHAIN+".img",b"metal")
        return zipfile.ZipFile(data)
    def test_renamed_bundle_and_manifest_shader_map(self):
        with self.archive() as z:
            root,_,hashes,_,audit=inspect_source(z)
            self.assertEqual(root,"Payload/Recovered_UUID.app")
            self.assertIn("shader_map.tsv",hashes)
            self.assertEqual(audit["shader_map_noncomment_lines"],23638)
    def test_reject_wrong_chain(self):
        with self.archive(chain="b-deadbeef") as z:
            with self.assertRaises(ValueError): inspect_source(z)
    def test_reject_missing_shader_image(self):
        with self.archive(shader=False) as z:
            with self.assertRaises(ValueError): inspect_source(z)
